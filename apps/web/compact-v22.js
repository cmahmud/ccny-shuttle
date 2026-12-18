import { serviceNotice } from "./service-calendar-v1.js";
import { selectArrivalSlots, arrivalTimeLabel, arrivalDirectionLabel, eligibleArrivalSnapshot, STALE_ARRIVAL_GRACE_MS, sourceArrivalWindow, sourceBusStatus } from "./arrival-ui-v3.js";
import { STOPS, OFFICIAL, evaluateFeed, observedAgeSeconds, ago, shortBusId, knownFleetFromPayload, busDisplayName, reportedBusContext, mapLocation, movingBearing } from "./compact-core-v10.js";
import { ROUTE_PATHS, ROUTE_STOPS, ROUTE_SOURCE } from "./route-data-v1.js";

const $ = (id) => document.getElementById(id);
let selected = "125";
let map = null;
let stopMarkers = new Map();
let routeLayers = [];
let routeStopMarkers = new Map();
let busMarkers = new Map();
let historicalMarkers = new Map();
let knownFleet = [];
// Last-reported positions are visible by default, always marked historical.
let showHistoricalPins = true;
let autoFramedFirstPositions = false;
const SAVED_FLEET_KEY = "ccny-shuttle-tab-last-fixes-v1";
let lastResult = { state: "offline", label: "GPS unavailable", message: "Live shuttle positions not connected", vehicles: [] };
let arrivalSnapshot = null;
let projectionSnapshot = null;
const SAVED_ARRIVALS_KEY = "ccny-student-arrivals-tab-v1";
function restoreArrivalSnapshot(now = Date.now()) {
  try {
    const raw = sessionStorage.getItem(SAVED_ARRIVALS_KEY);
    if (!raw || raw.length > 22000) return null;
    const data = JSON.parse(raw);
    if (!Number.isFinite(data.savedAt) || data.savedAt > now+10000 ||
        now-data.savedAt > STALE_ARRIVAL_GRACE_MS ||
        !eligibleArrivalSnapshot(data.snapshot,now,STALE_ARRIVAL_GRACE_MS)) return null;
    return data.snapshot;
  } catch { return null; }
}
function rememberArrivalSnapshot(snapshot, now = Date.now()) {
  if (!eligibleArrivalSnapshot(snapshot,now)) return;
  try {
    const recent={source:"student_public",experimental:true,calibrated:false,
      generatedAt:snapshot.generatedAt,stops:{}};
    for (const stop of ["125","135","marshak","145"]) {
      recent.stops[stop] = Array.isArray(snapshot.stops[stop]) ?
        snapshot.stops[stop].slice(0,8).map(item=>({
          vehicleId:item.vehicleId,busName:item.busName,direction:item.direction,
          arrivalAt:item.arrivalAt,earliestAt:item.earliestAt,latestAt:item.latestAt,
          providerPredictionsEnabled:item.providerPredictionsEnabled
        })) : [];
    }
    sessionStorage.setItem(SAVED_ARRIVALS_KEY,JSON.stringify({savedAt:now,snapshot:recent}));
  } catch { /* Tab storage is optional, never required for GPS. */ }
}
function clearArrivalSnapshot() {
  arrivalSnapshot=null;
  try { sessionStorage.removeItem(SAVED_ARRIVALS_KEY); } catch {}
}
let arrivalExpanded = false;
let inFlight = false;
let pollTimer = null;
// Public GPS is already source-timestamped and normally sampled ~12s apart.
// Poll every 5 s while at least one bus has fresh GPS, and slow down to 30 s
// when the feed has no fresh vehicles or after a fetch error.
export const POLL_MS = 5000;
export const STALE_POLL_MS = 30000;

// Reuse evaluateFeed()'s freshness decision (compact-core-v10.js validVehicle:
// freshness === "fresh" and observedAgeSeconds <= 30) instead of inventing a new cutoff.
export function nextPollDelayMs(result, failed = false) {
  if (failed) return STALE_POLL_MS;
  return result?.state === "live" && Array.isArray(result.vehicles) && result.vehicles.length > 0
    ? POLL_MS
    : STALE_POLL_MS;
}

function clearScheduledPoll() {
  if (pollTimer !== null) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

function scheduleNextPoll(delayMs) {
  clearScheduledPoll();
  if (document.hidden) return;
  pollTimer = setTimeout(() => {
    pollTimer = null;
    if (!document.hidden) poll();
  }, delayMs);
}

function status(label, state, message) {
  const top = $("top-status");
  top.classList.toggle("is-live", state === "live");
  top.classList.toggle("is-delayed", state === "delayed");
  top.classList.toggle("is-afterhours", state === "afterhours");
  $("top-status-label").textContent = label;
  const line = $("live-line");
  line.classList.toggle("is-live", state === "live");
  line.classList.toggle("is-delayed", state === "delayed");
  line.classList.toggle("is-afterhours", state === "afterhours");
  $("live-message").textContent = message;
  $("eta-description").textContent = state === "live"
    ? "Bus positions available · stop ETAs not calibrated"
    : state === "delayed"
      ? "GPS updates delayed · ETA unavailable"
      : state === "afterhours"
        ? "Outside listed service hours · no ETA"
        : "Waiting for verified GPS data";
}

function stopAreaUrl(stopKey) {
  const stop = STOPS[stopKey];
  return "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(stop.directions);
}

function selectStop(key, focusButton = false) {
  if (!STOPS[key]) return;
  selected = key;
  for (const button of document.querySelectorAll("[data-stop]")) {
    const chosen = button.dataset.stop === key;
    button.classList.toggle("is-selected", chosen);
    button.setAttribute("aria-selected", String(chosen));
    button.tabIndex = chosen ? 0 : -1;
    if (chosen && focusButton) button.focus();
  }
  const stop = STOPS[key];
  $("stop-panel").setAttribute("aria-labelledby", "tab-" + key);
  $("stop-name").textContent = stop.name;
  $("stop-location").textContent = stop.description;
  $("stop-directions").href = stopAreaUrl(key);
  $("stop-warning").textContent = stop.notice;
  arrivalExpanded = false;
  $("eta-value").textContent = "—";
  renderArrivals();
  renderBuses();
  highlightMap(key);
}

function busRow(bus, now) {
  // A real button lets a phone user jump directly from a reported bus
  // to its map marker; the displayed age is never an ETA.
  const row = document.createElement("button");
  row.type = "button";
  row.className = "bus-row bus-row-button";
  const name = busDisplayName(bus);
  const sourceCondition=sourceBusStatus(bus,now);
  // The source status already has its own badge; avoid saying "At stop" twice.
  const context=reportedBusContext(bus,now).split(" · ")
    .filter(value=>!["At stop","Moving","Stopped"].includes(value)).join(" · ");
  row.setAttribute("aria-label", "Locate " + name
    + " on map; GPS last reported " + ago(observedAgeSeconds(bus.observedAt, now))
    + "; source status: " + sourceCondition.label
    + (context ? "; " + context : ""));
  row.addEventListener("click", () => focusBusOnMap(bus.vehicleId));
  const left = document.createElement("span");
  left.className = "bus-summary";
  const title = document.createElement("strong");
  title.textContent = name;
  const heading=document.createElement("span");
  heading.className="bus-title-line";
  const condition=document.createElement("span");
  condition.className="bus-condition bus-condition-"+sourceCondition.kind;
  condition.classList.toggle("is-current",sourceCondition.live);
  condition.textContent=sourceCondition.label;
  heading.append(title,condition);
  left.append(heading);
  if (context) {
    const sub = document.createElement("small");
    sub.className = "bus-context";
    sub.textContent = context;
    left.append(sub);
  }
  const right = document.createElement("small");
  right.className = "bus-age";
  right.textContent = "GPS " + ago(observedAgeSeconds(bus.observedAt, now));
  row.append(left, right);
  return row;
}

function lastReportedClock(timestamp) {
  const value = Date.parse(timestamp);
  if (!Number.isFinite(value)) return "time unknown";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "short"
  }).format(new Date(value));
}

function validCachedFleet(data, now = Date.now()) {
  if (!data || !["samsara","student_public"].includes(data.source)
      || !Array.isArray(data.vehicles) || data.vehicles.length > 25
      || !Number.isFinite(data.savedAt)
      || data.savedAt > now + 30000 || now-data.savedAt > 24*3600000) return [];
  const sourceKind = data.source === "student_public" ?
    "third_party_observed" : "confirmed";
  const cachedById=new Map(data.vehicles.map(v=>[v.vehicleId,v]));
  return knownFleetFromPayload({
    source: data.source, vehicles: data.vehicles.map((v) =>
      ({ ...v, locationKind: sourceKind }))
  }, now).filter(v=>observedAgeSeconds(v.observedAt,now)<=24*3600).map(v=>{
    const cached=cachedById.get(v.vehicleId);
    const exact=cached && cached.observedAt===v.observedAt;
    return { ...v,
      reportedStatus: exact && ["moving","standing","standing_at_stop","stopped","inactive"]
        .includes(cached.reportedStatus) ? cached.reportedStatus : null,
      freshness:"stale",
    };
  });
}

function restoreLastPositions() {
  try {
    const stored = sessionStorage.getItem(SAVED_FLEET_KEY);
    if (!stored || stored.length > 12000) return [];
    return validCachedFleet(JSON.parse(stored));
  } catch {
    return [];
  }
}

function rememberLastPositions(source) {
  if (!["student_public", "samsara"].includes(source) || !knownFleet.length) return;
  try {
    // Tab-scoped, limited to public GPS fixes; no driver, location of the
    // student, device identifiers, credentials, or private response fields.
    sessionStorage.setItem(SAVED_FLEET_KEY, JSON.stringify({
      savedAt: Date.now(), source,
      vehicles: knownFleet.slice(0,25).map((b) => ({
        vehicleId: b.vehicleId, busName: b.busName,
        latitude: b.latitude, longitude: b.longitude,
        observedAt: b.observedAt,
        reportedStatus: b.reportedStatus,
        reportedDirection: b.reportedDirection
      }))
    }));
  } catch {
    // Storage is optional (private browsing, blocked, quota).
  }
}

function renderArrivals(now = Date.now()) {
  // A source report may be retained briefly during a GPS delay, NEVER as live.
  const freshRows = lastResult.state === "live" &&
    eligibleArrivalSnapshot(arrivalSnapshot,now)
    ? selectArrivalSlots(arrivalSnapshot,selected,now) : [];
  // These are newly refreshed source projections, NEVER confirmed arrivals.
  // A source can publish forecasts even while its buses' GPS is minutes old.
  const provisionalRows = ["live","delayed"].includes(lastResult.state) &&
    projectionSnapshot?.mode === "projection_without_fresh_gps" &&
    projectionSnapshot?.liveGPSConfirmed === false &&
    eligibleArrivalSnapshot(projectionSnapshot,now)
    ? selectArrivalSlots(projectionSnapshot,selected,now)
        .filter(entry => Date.parse(entry.arrivalAt)-now>60000 &&
          Number.isFinite(entry.gpsAgeSeconds) &&
          entry.gpsAgeSeconds>30 && entry.gpsAgeSeconds<=300).slice(0,2) : [];
  const fresh = freshRows.length>0;
  const projected = provisionalRows.length>0;
  const delayed = lastResult.state === "delayed" ||
    (lastResult.state === "offline" && navigator.onLine);
  const stale = !fresh && !projected && delayed &&
    eligibleArrivalSnapshot(arrivalSnapshot,now,STALE_ARRIVAL_GRACE_MS);
  const sourceRows = stale ? selectArrivalSlots(
    arrivalSnapshot,selected,now,STALE_ARRIVAL_GRACE_MS) : [];
  // Mixed GPS health is common: preserve the distinction PER BUS.
  const entries = [...freshRows.map(entry=>({...entry,isProjection:false})),
    ...provisionalRows.map(entry=>({...entry,isProjection:true})),
    ...sourceRows.map(entry=>({...entry,isProjection:false}))]
    .sort((x,y)=>Date.parse(x.arrivalAt)-Date.parse(y.arrivalAt)).slice(0,10);
  const visibleSnapshot=projected && !fresh ? projectionSnapshot : arrivalSnapshot;
  const panel = $("arrival-panel");
  panel.hidden = entries.length === 0;
  panel.classList.toggle("is-stale",stale && entries.length>0);
  panel.classList.toggle("is-projection",projected && !fresh && entries.length>0);
  panel.classList.toggle("has-mixed-projections",projected && fresh);
  $("stop-panel").classList.toggle("has-estimates",entries.length>0);
  const badge=$("eta-status");
  badge.textContent=entries.length ? (projected && fresh ? "Mixed GPS quality" :
    projected ? "GPS-old projections" :
    stale ? "Stale predictions" : "Experimental times") : "ETA unavailable";
  badge.classList.toggle("is-estimate",Boolean(entries.length && fresh));
  if (!entries.length) {
    $("arrival-rows").replaceChildren();
    $("arrival-more").hidden=true;
    return;
  }
  const shown=arrivalExpanded ? entries : entries.slice(0,3);
  const rows=$("arrival-rows");
  rows.replaceChildren();
  for (const [index,entry] of shown.entries()) {
    const row=document.createElement("div");
    row.className="arrival-row";
    row.setAttribute("role","listitem");
    const isNext=index===0 && !stale && !entry.isProjection;
    row.classList.toggle("is-next",isNext);
    row.classList.toggle("is-source-projection",Boolean(entry.isProjection));
    const bus=document.createElement("span");
    bus.className="arrival-bus";
    const headingLine=document.createElement("span");
    headingLine.className="arrival-bus-heading";
    const busName=typeof entry.busName==="string" && /^\d{1,4}$/.test(entry.busName)
      ? "Bus "+entry.busName : "Reported bus";
    const heading=document.createElement("strong");
    heading.textContent=busName;
    headingLine.append(heading);
    if (isNext) {
      const tag=document.createElement("span");
      tag.className="arrival-next-tag";
      tag.textContent="NEXT";
      headingLine.append(tag);
    }
    const subtitle=document.createElement("small");
    subtitle.textContent=arrivalDirectionLabel(entry.direction,selected);
    bus.append(headingLine,subtitle);
    if (entry.isProjection) {
      const freshness=document.createElement("small");
      freshness.className="arrival-gps-warning";
      freshness.textContent="GPS "+Math.ceil(entry.gpsAgeSeconds/60)+"m old · not live";
      bus.append(freshness);
    }
    const eta=document.createElement("span");
    eta.className="arrival-time-stack";
    const minutes=document.createElement("strong");
    minutes.className="arrival-estimate";
    // Stale countdowns are frozen as originally predicted, not silently decremented.
    const asOf=stale ? Date.parse(visibleSnapshot.generatedAt) : now;
    minutes.textContent=(entry.isProjection?"~":"")+arrivalTimeLabel(entry.arrivalAt,false,asOf);
    const clock=document.createElement("small");
    clock.className="arrival-clock-time";
    clock.textContent=arrivalTimeLabel(entry.arrivalAt,true,now);
    eta.setAttribute("aria-label",(entry.isProjection?"Unverified projection, GPS not live":
      stale?"Stale, unverified":"Experimental, unverified")+
      " student tracker estimate "+minutes.textContent+", "+clock.textContent);
    eta.append(minutes,clock);
    const windowLabel=sourceArrivalWindow(entry,asOf);
    if (windowLabel) {
      const bounds=document.createElement("small");
      bounds.className="arrival-source-window";
      bounds.textContent=windowLabel;
      bounds.title="Source-provided earliest/latest estimates, not a validated confidence interval";
      eta.append(bounds);
    }
    row.append(bus,eta);
    rows.append(row);
  }
  const more=$("arrival-more");
  more.hidden=entries.length<=3;
  if (!more.hidden) more.textContent=arrivalExpanded
    ? "Show fewer" : "Show "+(entries.length-3)+" more arrivals";
  const age=Math.max(0,Math.floor((now-Date.parse(visibleSnapshot.generatedAt))/1000));
  $("arrival-provenance").textContent=projected && fresh
    ? "SOURCE PROJECTION rows have old GPS and are not confirmed arrivals"
    : projected
    ? "SOURCE PROJECTION · GPS not live · Not a confirmed arrival · Updated "+age+"s ago"
    : stale
    ? "STALE · Last predicted "+age+"s ago · Not live · Expires after 2 min"
    : "Student tracker · Unverified estimates · Updated "+age+"s ago";
}

function renderBuses() {
  const list = $("vehicle-list");
  list.replaceChildren();
  const buses = ["live", "delayed"].includes(lastResult.state) ? lastResult.vehicles : [];
  const activeIds = new Set(buses.map((bus) => bus.vehicleId));
  const notReporting = knownFleet.filter((bus) => !activeIds.has(bus.vehicleId));
  if (!buses.length && !notReporting.length) {
    const placeholder = document.createElement("div");
    placeholder.className = "no-buses";
    placeholder.textContent = lastResult.state === "afterhours"
      ? "Outside listed service hours. No recent bus history available."
      : "No current or previously observed buses available.";
    list.append(placeholder);
    return;
  }
  if (buses.length) {
    const subheading = document.createElement("div");
    subheading.className = "fleet-section-label";
    subheading.textContent = lastResult.state === "delayed"
      ? "Recently seen · not live"
      : "Buses on route";
    list.append(subheading);
    const now = Date.now();
    for (const bus of buses.slice(0, 8)) list.append(busRow(bus, now));
  }
  if (notReporting.length) {
    const heading = document.createElement("div");
    heading.className = "fleet-section-label historical-heading";
    heading.textContent = "Last reported GPS (" + notReporting.length + ")";
    list.append(heading);
    for (const bus of notReporting.slice(0, 12)) {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "bus-row historical-bus-row historical-bus-button";
      row.setAttribute("aria-label", "View last reported location for " +
        busDisplayName(bus) + ", from " + lastReportedClock(bus.observedAt) +
        ". Not a current location.");
      row.addEventListener("click", () => focusHistoricalBusOnMap(bus.vehicleId));
      const info = document.createElement("span");
      info.className = "historical-bus-info";
      const name = document.createElement("strong");
      name.textContent = busDisplayName(bus);
      const time = document.createElement("small");
      time.className = "historical-time";
      const condition=sourceBusStatus(bus).label;
      time.textContent = "Last GPS " + ago(observedAgeSeconds(bus.observedAt)) +
        " · " + lastReportedClock(bus.observedAt) +
        (condition!=="Status unknown" ? " · " + condition : " · Status unknown");
      info.append(name, time);
      const locate = document.createElement("span");
      locate.className = "historical-view";
      locate.textContent = "Map ↗";
      locate.setAttribute("aria-hidden","true");
      row.append(info, locate);
      list.append(row);
    }
    const footnote = document.createElement("div");
    footnote.className = "fleet-disclaimer";
    footnote.textContent = "Not live or confirmed inactive. Buses may have moved.";
    list.append(footnote);
  }
}

function updateServiceAdvisory(result, now = new Date()) {
  const hasLiveBuses = result.state === "live" &&
    Array.isArray(result.vehicles) && result.vehicles.some(bus => bus.freshness === "fresh");
  const notice = serviceNotice(now, hasLiveBuses);
  const banner = $("service-advisory");
  banner.hidden = !notice;
  if (!notice) return;
  banner.dataset.kind = notice.kind;
  $("service-advisory-title").textContent = notice.title;
  $("service-advisory-detail").textContent = notice.detail;
  const link = $("service-advisory-link");
  link.href = notice.url;
  link.textContent = notice.sourceLabel + " ↗";
}

function setStatus(result) {
  lastResult = result;
  status(result.label, result.state, result.message);
  // Preserve a bounded, clearly stale source forecast during short GPS gaps.
  updateServiceAdvisory(result);
  renderArrivals();
  renderBuses();
  if (["live", "delayed"].includes(result.state) && result.vehicles.length) {
    drawBusMarkers(result.vehicles);
    $("map-update").textContent = result.vehicles.length +
      (result.state === "delayed" ? " last-seen GPS " : result.publicRelay ? " third-party GPS " : " official GPS ") +
      (result.vehicles.length === 1 ? "report" : "reports") +
      (result.state === "delayed" ? " · not live" : "");
  } else {
    clearBusMarkers();
    $("map-update").textContent = result.state === "delayed" ? "GPS delayed · no recent buses shown" : "No current bus positions";
  }
  const showableBuses = ["live", "delayed"].includes(result.state)
    ? result.vehicles : [];
  const mapBusesButton = $("map-buses");
  mapBusesButton.disabled = showableBuses.length === 0;
  $("map-buses-count").textContent = String(showableBuses.length);
  mapBusesButton.setAttribute("aria-label",
    result.state === "delayed"
      ? "Show recent, not-live bus positions on map"
      : "Show currently reporting buses on map");

  const historyCandidates = historicalCandidates();
  const historyToggle = $("map-history");
  historyToggle.disabled = historyCandidates.length === 0;
  historyToggle.setAttribute("aria-pressed", String(showHistoricalPins));
  historyToggle.title = showHistoricalPins ?
    "Hide last-reported bus locations" : "Show last-reported bus locations";
  historyToggle.setAttribute("aria-label", historyToggle.title);
  $("map-history-count").textContent = String(historyCandidates.length);
  if (showHistoricalPins && historyCandidates.length) {
    drawHistoricalMarkers(historyCandidates);
    const recentCount = result.vehicles.length;
    $("map-update").textContent = recentCount
      ? recentCount + " recent GPS · " + historyCandidates.length + " last-reported (not live)"
      : historyCandidates.length + " last-reported GPS location" +
        (historyCandidates.length === 1 ? "" : "s") + " · NOT live";
  } else {
    clearHistoricalMarkers();
  }
  $("map-update").classList.toggle("is-history",
    historicalMarkers.size > 0 && !busMarkers.size);
  if (!autoFramedFirstPositions && map && (busMarkers.size || historicalMarkers.size)) {
    autoFramedFirstPositions = true;
    // Keep the entire route visible on initial load. Only reframe GPS pins
    // if the bus is *outside* the already visible route overview.
    const markers=[...busMarkers.values(),...historicalMarkers.values()];
    const inOverview=map.getBounds();
    if (!routeLayers.length ||
        markers.some(marker=>!inOverview.contains(marker.getLatLng()))) {
      frameMarkers(markers,false);
    }
  }
}

function historicalCandidates() {
  const currentIds = new Set(lastResult.vehicles.map((v) => v.vehicleId));
  // Allow up to seven days of last-known history, always marked stale.
  return knownFleet.filter((v) => !currentIds.has(v.vehicleId)
    && observedAgeSeconds(v.observedAt) <= 7 * 24 * 3600);
}

function showMapOnPhone() {
  $("map-card").scrollIntoView({
    behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ?
      "instant" : "smooth",
    block: "center"
  });
}

function frameMarkers(markers, scrollToMap = true) {
  if (!map || !window.L || !markers.length) return;
  const points = markers.map((marker) => marker.getLatLng());
  if (points.length === 1) map.setView(points[0], 16, {animate:false});
  else map.fitBounds(window.L.latLngBounds(points),
    {padding:[45,45],maxZoom:16,animate:false});
  if (scrollToMap) showMapOnPhone();
}

function focusHistoricalBusOnMap(vehicleId) {
  if (!showHistoricalPins) {
    showHistoricalPins = true;
    setStatus(lastResult);
  }
  const marker = historicalMarkers.get(vehicleId);
  if (!marker || !map) return;
  map.setView(marker.getLatLng(), 17, {animate:false});
  marker.openPopup();
  showMapOnPhone();
}

function focusBusOnMap(vehicleId) {
  const marker = busMarkers.get(vehicleId);
  if (!map || !marker) return;
  const point = marker.getLatLng();
  map.setView(point, Math.max(map.getZoom(), 16), {animate: false});
  marker.openPopup();
  // Move the actual map into view rather than losing the selected bus
  // below the visible phone viewport.
  showMapOnPhone();
}

function focusAllReportingBuses() {
  if (!map || !window.L || !busMarkers.size) return;
  frameMarkers([...busMarkers.values()]);
}

function drawRoutes() {
  if (!map || !window.L) return;
  const palette = {NB:"#694edd",SB:"#b37df7"};
  for (const path of ROUTE_PATHS) {
    if (!["NB","SB"].includes(path.direction) || !Array.isArray(path.coordinates)
        || path.coordinates.length < 2) continue;
    const points = path.coordinates.filter((p) =>
      Array.isArray(p) && p.length === 2 &&
      p[0] >= 40.78 && p[0] <= 40.86 &&
      p[1] >= -74.02 && p[1] <= -73.88);
    if (points.length !== path.coordinates.length) continue;
    // Low-opacity outline gives the route legibility over detailed OSM tiles.
    const base = window.L.polyline(points,{
      color:"#ffffff",weight:10,opacity:.83,interactive:false
    }).addTo(map);
    const route = window.L.polyline(points,{
      color:palette[path.direction],weight:5,opacity:.94,
      lineCap:"round",lineJoin:"round",
      dashArray:path.direction==="SB"?"8 10":null
    }).addTo(map);
    const popup = document.createElement("div");
    const strong = document.createElement("strong");
    strong.textContent = path.direction==="NB" ?
      "Northbound route" : "Southbound route";
    const note = document.createElement("div");
    note.textContent = ROUTE_SOURCE +
      ". Source-drawn path; road turns and pickup points must be field-verified.";
    popup.append(strong,note);
    route.bindPopup(popup);
    routeLayers.push(base,route);
  }
  // Student-public approximate stop coordinates fill gaps where our old
  // UI intentionally had no surveyed 135th/Marshak pins.
  for(const key of ["135","marshak"]) {
    const stop = ROUTE_STOPS[key];
    if (!stop || !stop.point) continue;
    const popup = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = stop.label;
    const note = document.createElement("div");
    note.textContent = "Approximate stop location via student tracker." +
      (key==="135"?" Northbound, on request.":"") +
      " Verify the posted stop sign before boarding.";
    popup.append(name,note);
    const marker = window.L.circleMarker(stop.point,{
      radius:7,color:"#fff",weight:3,
      fillColor:"#694edd",fillOpacity:.95
    }).addTo(map).bindPopup(popup);
    marker.on("click",()=>selectStop(key));
    routeStopMarkers.set(key,marker);
  }
  // Route and official UI pins have their own markers and can be toggled
  // separately from historical bus telemetry.
  if (routeLayers.length) {
    $("map-route-source").textContent = "Route via student tracker · approximate";
  }
}

function fitRouteOverview() {
  if (!map || !window.L) return;
  const bounds = [...stopMarkers.values()].map(marker=>marker.getLatLng());
  for (const layer of routeLayers) {
    const candidate=layer.getBounds?.();
    if (candidate?.isValid()) {
      bounds.push(candidate.getSouthWest(),candidate.getNorthEast());
    }
  }
  if (bounds.length) {
    map.fitBounds(window.L.latLngBounds(bounds),
      {padding:[30,30],maxZoom:14,animate:false});
  }
}

function markerIcon(kind, highlighted = false) {
  const className = kind === "campus" ? "stop-pin campus-pin" : "stop-pin";
  return window.L.divIcon({
    className: "",
    html: '<div class="' + className + '" style="' + (highlighted ? "outline:3px solid #7770ff66;outline-offset:3px;" : "") + 'width:20px;height:20px"></div>',
    iconSize: [22, 22], iconAnchor: [11, 11]
  });
}

function initMap() {
  const container = $("map");
  if (!window.L) {
    container.textContent = "Stop map unavailable. Use Find pickup area to open directions.";
    container.className = "map-placeholder";
    return;
  }
  map = window.L.map(container, { zoomControl: false, scrollWheelZoom: false, attributionControl: true });
  window.L.control.zoom({ position: "topright" }).addTo(map);
  window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors'
  }).addTo(map);
  drawRoutes();
  for (const [key, stop] of Object.entries(STOPS)) {
    if (!stop.point) continue; // Do not fabricate 135th or Marshak coordinates.
    const popup = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = stop.name;
    const desc = document.createElement("div");
    desc.textContent = stop.description + " · approximate area";
    popup.append(title, desc);
    const marker = window.L.marker(stop.point, { icon: markerIcon(stop.kind, key === selected) })
      .bindPopup(popup).on("click", () => selectStop(key));
    marker.addTo(map);
    stopMarkers.set(key, marker);
  }
  fitRouteOverview();
  window.addEventListener("resize", () => map.invalidateSize());
  setTimeout(() => map && map.invalidateSize(), 100);
}

function highlightMap(key) {
  if (!map) return;
  for (const [stopKey, marker] of stopMarkers) marker.setIcon(markerIcon(STOPS[stopKey].kind, stopKey === key));
  for (const [stopKey, marker] of routeStopMarkers) {
    const highlighted=stopKey===key;
    marker.setStyle({radius:highlighted?9:7,weight:highlighted?4:3,
      color:"#fff",fillColor:highlighted?"#5840da":"#694edd"});
  }
  const stop = STOPS[key];
  if (stop.point) map.setView(stop.point, Math.max(map.getZoom(), 15), { animate: true });
  // 135th and Marshak stop coordinates are sourced from the student map,
  // not field surveyed. We can focus those route stop markers, but don't
  // assert the point is the exact place to board.
  else if (ROUTE_STOPS[key]?.point) map.setView(ROUTE_STOPS[key].point, 15, {animate:true});
  else map.setView(STOPS.nac.point, 15, { animate: true });
}

function clearBusMarkers() {
  if (map) for (const marker of busMarkers.values()) map.removeLayer(marker);
  busMarkers.clear();
}

function clearHistoricalMarkers() {
  if (map) for (const marker of historicalMarkers.values()) map.removeLayer(marker);
  historicalMarkers.clear();
}

function distanceBetweenReportedPoints(a, b) {
  const metersPerDegree = 111195;
  const lngScale = Math.cos(a.latitude * Math.PI / 180);
  return metersPerDegree * Math.hypot(
    a.latitude-b.latitude, (a.longitude-b.longitude)*lngScale
  );
}

function labelPositionFor(bus, buses) {
  // Split only screen-space *labels*, never the GPS anchor itself.
  // Overlapping source fixes are intentionally still geolocated correctly.
  const nearby = buses.filter((item) =>
    distanceBetweenReportedPoints(item,bus) < 40
  ).sort((a,b) => String(a.vehicleId).localeCompare(String(b.vehicleId)));
  if (nearby.length < 2) return "solo";
  const index = nearby.findIndex((item) => item.vehicleId === bus.vehicleId);
  return ["label-ne","label-sw","label-nw","label-se"][index % 4];
}

function drawHistoricalMarkers(buses) {
  if (!map || !window.L) return;
  const visible = new Set();
  for (const bus of buses) {
    visible.add(bus.vehicleId);
    const popup = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = busDisplayName(bus) + " · last reported";
    const note = document.createElement("div");
    note.textContent = lastReportedClock(bus.observedAt) + " (" +
      ago(observedAgeSeconds(bus.observedAt)) + "). Last recorded GPS only." +
      " This bus may have moved.";
    const directions = document.createElement("a");
    directions.href = "https://www.google.com/maps/search/?api=1&query=" +
      encodeURIComponent(bus.latitude + "," + bus.longitude);
    directions.target = "_blank";
    directions.rel = "noopener noreferrer";
    directions.textContent = "Open recorded point in Maps ↗";
    popup.append(title,note,directions);
    const number = typeof bus.busName === "string" && /^[0-9]{1,3}$/.test(bus.busName)
      ? bus.busName : "•";
    const labelPosition = labelPositionFor(bus, buses);
    const icon = window.L.divIcon({
      className: "",
      html: '<div class="vehicle-pin historical-pin ' + labelPosition +
        '"><span class="history-anchor"></span>' +
        '<span class="history-stem"></span><span class="history-label">' +
        number + '</span></div>',
      // Tiny raw GPS anchor remains centered at the original coordinates;
      // label displacement is a *screen-space annotation* only.
      iconSize: [12,12], iconAnchor: [6,6]
    });
    const existing = historicalMarkers.get(bus.vehicleId);
    if (existing) {
      const pos = existing.getLatLng();
      if (pos.lat !== bus.latitude || pos.lng !== bus.longitude) {
        existing.setLatLng([bus.latitude,bus.longitude]);
      }
      if (existing._ccnyDisplayNumber !== number ||
          existing._ccnyLabelPosition !== labelPosition) {
        existing.setIcon(icon);
        existing._ccnyDisplayNumber = number;
        existing._ccnyLabelPosition = labelPosition;
      }
      existing.setPopupContent(popup);
    } else {
      const marker = window.L.marker(
        [bus.latitude,bus.longitude], { icon }
      ).bindPopup(popup).addTo(map);
      marker._ccnyDisplayNumber = number;
      marker._ccnyLabelPosition = labelPosition;
      historicalMarkers.set(bus.vehicleId, marker);
    }
  }
  for (const [id,marker] of historicalMarkers) {
    if (!visible.has(id)) {
      map.removeLayer(marker);
      historicalMarkers.delete(id);
    }
  }
}

function drawBusMarkers(buses) {
  if (!map || !window.L) return;
  const visible = new Set();
  for (const bus of buses) {
    visible.add(bus.vehicleId);
    const popup = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = busDisplayName(bus);
    const details = reportedBusContext(bus);
    const point = mapLocation(bus);
    const sub = document.createElement("div");
    sub.textContent = (point.smoothed ? "Stationary GPS marker stabilized · " : "") +
      (details ? details + " · " : "") +
      (lastResult.state === "delayed" ? "Last seen (not live)" :
      lastResult.publicRelay ? "Student tracker report" : "Official GPS")
      + " · " + ago(observedAgeSeconds(bus.observedAt)) + " · no stop ETA";
    popup.append(title, sub);
    const bearing = lastResult.state==="live" ? movingBearing(bus) : null;
    const isMoving = bearing !== null;
    const label = (typeof bus.busName === "string" && /^[0-9]{1,3}$/.test(bus.busName))
      ? bus.busName : "";
    const icon = window.L.divIcon({
      className:"",
      html: isMoving
        ? '<div class="vehicle-arrow-wrap"><div class="vehicle-arrow"' +
            ' style="transform:rotate(' + bearing + 'deg)">' +
            '<svg viewBox="0 0 32 38" aria-hidden="true"><path' +
            ' d="M16 2L30 34L16 28L2 34Z" fill="currentColor" stroke="#fff"' +
            ' stroke-width="2.7" stroke-linejoin="round"/></svg>' +
            '</div>' + (label ? '<span class="arrow-number">' + label + '</span>' : '') +
            '</div>'
        : '<div class="vehicle-pin reporting-bus' +
          (lastResult.state === "delayed" ? ' last-seen' : lastResult.publicRelay ? ' third-party' : '') +
          '"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">' +
          '<rect x="5" y="3.5" width="14" height="15" rx="3" fill="none" stroke="currentColor" stroke-width="2"/>' +
          '<path d="M5 12h14M8 19v2m8-2v2" fill="none" stroke="currentColor" stroke-width="2"/>' +
          '<circle cx="8.5" cy="15.5" r="1" fill="currentColor"/>' +
          '<circle cx="15.5" cy="15.5" r="1" fill="currentColor"/>' +
          '</svg></div>',
      iconSize: isMoving ? [34,42] : [27,27],
      iconAnchor: isMoving ? [17,20] : [13,13]
    });
    const state = lastResult.state === "delayed" ? "delayed" :
      lastResult.publicRelay ? "student" : "official";
    const iconState = state + ":" +
      (isMoving ? "arrow:" + Math.round(bearing / 4) * 4 + ":" + label : "stopped");

    const existing = busMarkers.get(bus.vehicleId);
    if (existing) {
      const old = existing.getLatLng();
      if (old.lat !== point.latitude || old.lng !== point.longitude) {
        existing.setLatLng([point.latitude,point.longitude]);
      }
      if (existing._ccnyState !== iconState) {
        existing.setIcon(icon);
        existing._ccnyState = iconState;
      }
      existing.setPopupContent(popup);
    } else {
      const marker = window.L.marker(
        [point.latitude,point.longitude], { icon }
      ).bindPopup(popup).addTo(map);
      marker._ccnyState = iconState;
      busMarkers.set(bus.vehicleId, marker);
    }
  }
  for (const [id,marker] of busMarkers) {
    if (!visible.has(id)) {
      map.removeLayer(marker);
      busMarkers.delete(id);
    }
  }
}

async function poll() {
  if (inFlight || document.hidden) return;
  clearScheduledPoll();
  inFlight = true;
  let nextDelay = STALE_POLL_MS;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 6500);
  try {
    const resp = await fetch("/api/v1/vehicles", { cache: "no-store", signal: controller.signal });
    if (!resp.ok) throw new Error("Status HTTP " + resp.status);
    const data = await resp.json();
    const rawById=new Map(Array.isArray(data.vehicles) ?
      data.vehicles.map(bus=>[bus.vehicleId,bus]) : []);
    const freshFleet = knownFleetFromPayload(data, Date.now()).map(bus=>{
      const original=rawById.get(bus.vehicleId);
      // Tie any saved status to exactly the observed GPS timestamp.
      const matched=original && original.observedAt===bus.observedAt;
      return { ...bus,
        reportedStatus:matched && ["moving","standing","standing_at_stop","stopped","inactive"]
          .includes(original.reportedStatus) ? original.reportedStatus : null,
        reportedDirection:matched && ["NB","SB"].includes(original.reportedDirection)
          ? original.reportedDirection : null,
        freshness:original?.freshness || null,
      };
    });
    if (freshFleet.length) {
      knownFleet = freshFleet;
      rememberLastPositions(data.source);
    } else if (!knownFleet.length) {
      knownFleet = restoreLastPositions();
    }
    const evaluated = evaluateFeed(data, Date.now());
    if (evaluated.state === "delayed" && data.source === "student_public") {
      const ages=(Array.isArray(data.vehicles) ? data.vehicles : [])
        .map(bus=>observedAgeSeconds(bus.observedAt,Date.now()))
        .filter(age=>Number.isFinite(age) && age>=0);
      if (ages.length) {
        const oldestRelevant=Math.min(...ages);
        const minutes=Math.max(1,Math.floor(oldestRelevant/60));
        evaluated.label="Student GPS "+minutes+"m old";
        evaluated.message="Student feed reachable; newest GPS position " + minutes +
          " minutes old. Bus status and position are NOT live.";
      }
    }
    // Third-party projections are kept only while this API response is fresh;
    // unlike a historic live ETA, they are not persisted to sessionStorage.
    projectionSnapshot=(data.source === "student_public" &&
      eligibleArrivalSnapshot(data.sourceUnverifiedProjections,Date.now()) &&
      data.sourceUnverifiedProjections?.mode === "projection_without_fresh_gps" &&
      data.sourceUnverifiedProjections?.liveGPSConfirmed === false)
      ? data.sourceUnverifiedProjections : null;
    if (data.source !== "student_public") {
      clearArrivalSnapshot();
    } else if (evaluated.state === "live") {
      arrivalSnapshot=data.sourceArrivalEstimates;
      if (eligibleArrivalSnapshot(arrivalSnapshot,Date.now())) {
        rememberArrivalSnapshot(arrivalSnapshot);
      } else clearArrivalSnapshot();
    } else if (!arrivalSnapshot) {
      arrivalSnapshot=restoreArrivalSnapshot();
    }
    setStatus(evaluated);
    nextDelay = nextPollDelayMs(evaluated, false);
  } catch {
    nextDelay = nextPollDelayMs(null, true);
    projectionSnapshot=null; // Offline: never replay dynamic projections.
    // Preserve *only* old, explicitly historical GPS reports during network
    // loss. Never replay an in-memory observation as live or predict an ETA.
    if (!knownFleet.length) knownFleet = restoreLastPositions();
    setStatus({ state: "offline", label: navigator.onLine ?
      "GPS unavailable" : "Device offline",
      message: knownFleet.length
        ? "Last known positions shown · NOT live GPS"
        : navigator.onLine ? "GPS status request failed" : "No internet · stop map only",
      vehicles: [] });
  } finally {
    clearTimeout(timeout);
    inFlight = false;
    // Chain the next poll with setTimeout so the delay can switch between 5 s and 30 s.
    if (!document.hidden) scheduleNextPoll(nextDelay);
  }
}

function bindStopTabs() {
  const tabs = [...document.querySelectorAll("[data-stop]")];
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => selectStop(tab.dataset.stop));
    tab.addEventListener("keydown", (event) => {
      const next = event.key === "ArrowRight" ? (index + 1) % tabs.length :
        event.key === "ArrowLeft" ? (index - 1 + tabs.length) % tabs.length :
        event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : null;
      if (next === null) return;
      event.preventDefault();
      selectStop(tabs[next].dataset.stop, true);
    });
  });
}

function initApp() {
  bindStopTabs();
  $("arrival-more").addEventListener("click", () => {
    arrivalExpanded = !arrivalExpanded;
    renderArrivals();
  });
  $("map-buses").addEventListener("click", focusAllReportingBuses);
  $("map-history").addEventListener("click", () => {
    showHistoricalPins = !showHistoricalPins;
    setStatus(lastResult);
    if (showHistoricalPins && historicalMarkers.size) {
      frameMarkers([...historicalMarkers.values()]);
    }
  });
  $("map-reset").addEventListener("click", fitRouteOverview);
  selectStop("125");
  updateServiceAdvisory(lastResult);
  initMap();
  // Restore a tab-scoped last-known snapshot before requesting the latest
  // source. Saved records are historical only; never classified live.
  arrivalSnapshot = restoreArrivalSnapshot();
  knownFleet = restoreLastPositions();
  if (knownFleet.length) {
    setStatus({state:"offline",label:"Checking GPS",
      message:"Previous GPS reports available · NOT live",vehicles:[]});
  }
  poll();
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      clearScheduledPoll();
      clearBusMarkers();
      clearHistoricalMarkers();
    } else {
      // Poll immediately when returning to the tab, then continue at the right rate.
      poll();
    }
  });
  window.addEventListener("offline", () => {
    if (!knownFleet.length) knownFleet = restoreLastPositions();
    setStatus({ state: "offline", label: "Device offline",
      message: knownFleet.length
        ? "Saved last GPS reports · NOT live positions"
        : "No internet · saved stop information only", vehicles: [] });
  });
  window.addEventListener("online", () => poll());
  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", () => navigator.serviceWorker.register("/service-worker.js").catch(() => {}));
  }
}

if (typeof document !== "undefined" && $("stop-tabs")) {
  initApp();
}
