'use strict';

const listing = document.querySelector('#listing');
const fields = listing.elements;
const gallery = document.querySelector('#media');
const input = fields.media_files;
const drop = input.closest('.drop');
const links = document.querySelector('#links');
const maxFiles = Number(gallery.dataset.limit);
const files = [];

function validateCount() {
    const retained = gallery.querySelectorAll('input:not(:checked)').length;
    const urls = [...links.querySelectorAll('input')].filter(entry => entry.value.trim());
    const valid = retained + urls.length + files.length <= maxFiles;
    document.querySelector('#media-error').hidden = valid;
    listing.querySelector('.publish button').disabled = !valid;
}

function syncFiles() {
    const data = new DataTransfer();
    for (const file of files) data.items.add(file);
    input.files = data.files;
    validateCount();
}

function addFiles(selection) {
    for (const file of selection) {
        files.push(file);
        const card = document.createElement('div');
        const preview = document.createElement(file.type.startsWith('video/') ? 'video' : 'img');
        preview.src = URL.createObjectURL(file);
        preview.alt = file.name;
        preview.muted = true;
        preview.playsInline = true;
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.textContent = gallery.dataset.remove;
        remove.addEventListener('click', () => {
            URL.revokeObjectURL(preview.src);
            files.splice(files.indexOf(file), 1);
            card.remove();
            syncFiles();
        });
        card.append(preview, remove);
        gallery.append(card);
    }
    syncFiles();
}

if (typeof DataTransfer !== 'undefined') {
    input.addEventListener('change', () => addFiles([...input.files]));
    drop.addEventListener('dragover', event => {
        event.preventDefault();
        drop.classList.add('dragging');
    });
    drop.addEventListener('dragleave', () => drop.classList.remove('dragging'));
    drop.addEventListener('drop', event => {
        event.preventDefault();
        drop.classList.remove('dragging');
        addFiles([...event.dataTransfer.files]);
    });
}
gallery.addEventListener('change', validateCount);
links.addEventListener('input', validateCount);
document.querySelector('#more-link').addEventListener('click', event => {
    const extra = links.querySelector('input').cloneNode();
    extra.value = '';
    links.insertBefore(extra, event.target);
    extra.focus();
    event.target.hidden = links.querySelectorAll('input').length >= maxFiles;
});
listing.addEventListener('invalid', event => {
    const parent = event.target.closest('details');
    if (parent) parent.open = true;
}, true);

const places = document.querySelector('#places');
places?.addEventListener('change', () => {
    if (!places.value) return;
    const place = places.selectedOptions[0].dataset;
    fields.general_location.value = place.area;
    fields.specific_location.value = place.spot;
    fields.location_latitude.value = place.lat;
    fields.location_longitude.value = place.lng;
    fields.set_as_default_location.checked = place.default === 'true';
});
fields.general_location.addEventListener('input', () => {
    fields.location_latitude.value = '';
    fields.location_longitude.value = '';
    if (places) places.value = '';
});
listing.addEventListener('submit', () => {
    fields.campus_location.value = '';
    listing.querySelector('.publish button').disabled = true;
});
window.addEventListener('pageshow', validateCount);

// Load the map only if the seller chooses it. Manual location entry stays available.
const mapDialog = document.querySelector('#location-map');
const placeLabel = document.querySelector('#place-label');
const applyPlace = document.querySelector('#apply-place');
let map, marker, picked, lookup;
function choose(lat, lng, label) {
    lookup?.abort();
    picked = {lat, lng, label};
    placeLabel.textContent = label;
    applyPlace.disabled = false;
    if (map) {
        marker.setLatLng([lat, lng]);
        map.panTo([lat, lng]);
    }
}
function locate(lat, lng) {
    choose(lat, lng, lat.toFixed(5) + ', ' + lng.toFixed(5));
    lookup = new AbortController();
    fetch('https://nominatim.openstreetmap.org/reverse?format=json&lat=' + lat + '&lon=' + lng, {signal: lookup.signal})
        .then(response => response.json())
        .then(data => {
            if (data.display_name) choose(lat, lng, data.display_name.split(',').slice(0, 3).join(','));
        })
        .catch(() => {}); // Keep the coordinates if the address service is unavailable.
}
function showMap() {
    const lat = Number(fields.location_latitude.value || -6.1659);
    const lng = Number(fields.location_longitude.value || 39.2026);
    if (!map) {
        map = L.map('map');
        L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png?key=cb1_4te9_1_204d0952a6071fdc4f994e0c', {
            subdomains: 'abcd', maxZoom: 20,
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>'
        }).addTo(map);
        marker = L.marker([lat, lng], {draggable: true}).addTo(map);
        marker.on('dragend', () => {
            const point = marker.getLatLng();
            locate(point.lat, point.lng);
        });
        map.on('click', event => locate(event.latlng.lat, event.latlng.lng));
    }
    map.invalidateSize();
    map.setView([lat, lng], 15);
    marker.setLatLng([lat, lng]);
    if (picked) choose(picked.lat, picked.lng, picked.label);
    else if (fields.location_latitude.value && fields.location_longitude.value) {
        choose(lat, lng, fields.general_location.value);
    }
}

document.querySelector('[data-open="location-map"]').addEventListener('click', () => {
    picked = null;
    applyPlace.disabled = true;
    placeLabel.textContent = '';
    document.querySelector('#find-place').reset();
    if (window.L) return showMap();
    if (document.querySelector('#map-library')) return;
    const style = document.createElement('link');
    style.rel = 'stylesheet';
    style.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
    style.integrity = 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=';
    style.crossOrigin = 'anonymous';
    const script = document.createElement('script');
    script.id = 'map-library';
    script.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
    script.integrity = 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=';
    script.crossOrigin = 'anonymous';
    script.onload = showMap;
    script.onerror = () => {
        script.remove();
        placeLabel.textContent = placeLabel.dataset.failed;
    };
    document.head.append(style, script);
});
mapDialog.addEventListener('close', () => lookup?.abort());
mapDialog.querySelectorAll('[data-lat]').forEach(button => button.addEventListener('click', () => {
    choose(Number(button.dataset.lat), Number(button.dataset.lng), button.dataset.name);
}));
document.querySelector('#find-place').addEventListener('submit', async event => {
    event.preventDefault();
    lookup?.abort();
    lookup = new AbortController();
    const params = new URLSearchParams({format: 'json', q: event.target.elements.place.value, limit: 1});
    try {
        const response = await fetch('https://nominatim.openstreetmap.org/search?' + params, {signal: lookup.signal});
        const [result] = await response.json();
        if (result) choose(Number(result.lat), Number(result.lon), result.display_name.split(',').slice(0, 3).join(','));
        else placeLabel.textContent = placeLabel.dataset.failed;
    } catch (error) {
        if (error.name !== 'AbortError') placeLabel.textContent = placeLabel.dataset.failed;
    }
});
document.querySelector('#gps').addEventListener('click', () => {
    const failed = () => { placeLabel.textContent = placeLabel.dataset.failed; };
    if (!navigator.geolocation) return failed();
    navigator.geolocation.getCurrentPosition(position => {
        if (mapDialog.open) locate(position.coords.latitude, position.coords.longitude);
    }, failed, {enableHighAccuracy:true, timeout:15000});
});
applyPlace.addEventListener('click', () => {
    fields.location_latitude.value = picked.lat;
    fields.location_longitude.value = picked.lng;
    fields.general_location.value = picked.label;
    if (places) places.value = '';
    mapDialog.close();
});
