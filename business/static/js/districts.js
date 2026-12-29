'use strict';
const companyForm = document.querySelector('#company');
const {region, district} = companyForm.elements;
const retry = document.querySelector('#district-retry');
let pending;

async function updateDistricts() {
    pending?.abort();
    const current = new AbortController();
    pending = current;
    retry.hidden = true;
    district.replaceChildren(new Option('—', ''));
    district.disabled = true;
    if (!region.value) return;
    try {
        const response = await fetch(companyForm.dataset.districts + '?region=' + encodeURIComponent(region.value), {signal: current.signal});
        if (!response.ok) throw new Error();
        const choices = await response.json();
        for (const choice of choices) district.add(new Option(choice.name, choice.id));
        district.disabled = false;
    } catch (error) {
        if (error.name !== 'AbortError') retry.hidden = false;
    }
}
region.addEventListener('change', updateDistricts);
retry.addEventListener('click', updateDistricts);
district.disabled = !region.value;
