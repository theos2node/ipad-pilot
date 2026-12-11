'use strict';
const video = document.getElementById('video');
const label = document.getElementById('status');
const button = document.getElementById('toggle');
const key = location.hash.slice(1);
history.replaceState(null, '', location.pathname);
let authorized = false, watching = false, player = null, source = null, busy = false, heartbeatTimer = null;
let playGeneration = 0, reconnects = 0;
async function api(route, body) {
  const response = await fetch('/watch/' + route, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body), credentials:'same-origin', cache:'no-store'});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Live viewer unavailable.');
  return result;
}
function clearPlayer() {
  if (player) {player.destroy(); player = null;}
  video.pause(); video.removeAttribute('src'); video.load(); source = null;
}
function leave() {
  if (authorized) fetch('/watch/leave', {method:'POST',headers:{'Content-Type':'application/json'},body:'{}',credentials:'same-origin',keepalive:true}).catch(()=>{});
}
function pause(message = 'Paused. Capture stopped.') {
  watching = false; playGeneration++; clearInterval(heartbeatTimer); heartbeatTimer = null;
  clearPlayer(); leave(); button.textContent = 'Watch live'; label.textContent = message;
}
async function attach(url) {
  clearPlayer(); source = url;
  if (window.Hls && Hls.isSupported()) {
    player = new Hls({enableWorker:true,liveSyncDurationCount:2,liveMaxLatencyDurationCount:5,maxBufferLength:6,backBufferLength:0,manifestLoadingMaxRetry:2,levelLoadingMaxRetry:2,fragLoadingMaxRetry:2});
    player.on(Hls.Events.ERROR, (_, data) => {
      if (!data.fatal || !watching) return;
      if (reconnects++ < 2) {clearPlayer(); label.textContent = 'Reconnecting live picture…';}
      else pause('Live playback interrupted (' + data.details + '). Tap Watch live to retry.');
    });
    player.loadSource(url); player.attachMedia(video);
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = url;
  } else {pause('This browser does not support H.264 live playback. Try Safari or Chrome.'); return;}
  try {await video.play();} catch (_) {if (watching) pause('Tap Watch live to start playback.');}
}
async function heartbeat() {
  if (busy || !watching) return;
  if (document.hidden) {pause('Paused while this page is hidden.'); return;}
  if (source && video.paused && video.readyState >= 2) {pause(); return;}
  busy = true;
  const generation = playGeneration;
  try {
    const state = await api('heartbeat', {active:true});
    if (!watching || generation !== playGeneration) return;
    if (state.error && !state.retrying) {pause(state.error); return;}
    label.textContent = state.ready ? 'Live · ' + (state.dimensions || []).join(' × ') : state.message;
    if (state.ready && state.media_url !== source) await attach(state.media_url);
  } catch (error) {pause(error.message);}
  finally {busy = false;}
}
async function watch() {
  if (!authorized || document.hidden) return;
  watching = true; playGeneration++; reconnects = 0;
  button.textContent = 'Pause'; label.textContent = 'Starting live view…';
  await heartbeat();
  if (watching) heartbeatTimer = setInterval(heartbeat, 4000);
}
button.addEventListener('click', () => watching ? pause() : watch());
document.addEventListener('visibilitychange', () => {if (document.hidden && watching) pause('Paused while this page is hidden. Tap Watch live to resume.');});
window.addEventListener('pagehide', () => {watching = false; leave();});
video.addEventListener('error', () => {if (watching && !player) pause('Live playback interrupted (media ' + (video.error?.code || '?') + '). Tap Watch live to retry.');});
(async () => {
  try {
    await api('open', {key}); authorized = true; button.disabled = false;
    if (!document.hidden) await watch(); else label.textContent = 'Ready. Tap Watch live.';
  } catch (error) {label.textContent = error.message + ' Reopen your original private viewing link.';}
})();
