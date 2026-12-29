'use strict';

const toast = document.querySelector('.toast');
let toastTimer;
function notify(text, cart = false) {
    clearTimeout(toastTimer);
    toast.querySelector('span').textContent = text;
    toast.querySelector('a').hidden = !cart;
    toast.hidden = false;
    toastTimer = setTimeout(() => { toast.hidden = true; }, 3000);
}

const themeButtons = document.querySelectorAll('button[data-theme]');
function markTheme() {
    const active = document.documentElement.dataset.theme || 'light';
    themeButtons.forEach(button => button.setAttribute('aria-pressed', button.dataset.theme === active));
}
markTheme();
themeButtons.forEach(button => button.addEventListener('click', () => {
    const theme = button.dataset.theme;
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('uc_theme', theme); } catch {}
    markTheme();
}));

document.querySelectorAll('[data-open]').forEach(button => button.addEventListener('click', () => {
    document.getElementById(button.dataset.open).showModal();
}));
document.querySelectorAll('dialog').forEach(dialog => dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
}));
document.querySelectorAll('[data-dismiss]').forEach(button => button.addEventListener('click', () => button.parentElement.remove()));
document.querySelector('.rail [aria-current]')?.scrollIntoView({block: 'nearest', inline: 'nearest'});

const search = document.querySelector('.search');
const suggestions = search.querySelector('.suggestions');
const query = search.elements.q;
let timer, controller;
function closeSearch() {
    controller?.abort();
    clearTimeout(timer);
    suggestions.hidden = true;
}
async function suggest(term) {
    controller = new AbortController();
    const params = new URLSearchParams({q: term});
    if (search.elements.area) params.set('area', search.elements.area.value);
    if (search.elements.category) params.set('category', search.elements.category.value);
    try {
        const response = await fetch(search.dataset.suggest + '?' + params, {signal: controller.signal});
        const data = await response.json();
        if (query.value.trim() !== term) return;
        suggestions.replaceChildren();
        for (const result of [...data.categories.slice(0, 2), ...data.items.slice(0, 6)]) {
            const link = document.createElement('a');
            link.href = result.url;
            if (result.image) {
                const img = new Image();
                img.alt = '';
                img.src = result.image;
                link.append(img);
            }
            link.append(result.title || result.name);
            suggestions.append(link);
        }
        suggestions.hidden = !suggestions.childElementCount;
    } catch (error) {
        if (error.name !== 'AbortError') suggestions.hidden = true;
    }
}
query.addEventListener('input', () => {
    closeSearch();
    const term = query.value.trim();
    if (term) timer = setTimeout(() => suggest(term), 180);
});
search.addEventListener('keydown', event => {
    if (suggestions.hidden) return;
    if (event.key === 'Escape') {
        event.preventDefault();
        closeSearch();
        query.focus();
    } else if (['ArrowUp', 'ArrowDown'].includes(event.key)) {
        event.preventDefault();
        const links = [query, ...suggestions.children];
        const delta = event.key === 'ArrowDown' ? 1 : -1;
        links[(links.indexOf(document.activeElement) + delta + links.length) % links.length].focus();
    }
});
document.addEventListener('pointerdown', event => { if (!search.contains(event.target)) closeSearch(); });
document.addEventListener('focusin', event => { if (!search.contains(event.target)) closeSearch(); });

// Cart and saved forms still submit normally without JavaScript.
document.addEventListener('submit', async event => {
    const form = event.target;
    if (form.dataset.confirm && !confirm(form.dataset.confirm)) {
        event.preventDefault();
        return;
    }
    if (!form.dataset.action || event.submitter?.name === 'buy_now') return;
    event.preventDefault();
    const button = event.submitter || form.querySelector('button');
    if (button.disabled) return;
    const body = new FormData(form);
    button.disabled = true;
    try {
        const response = await fetch(form.action, {
            method: 'POST', body, headers: {'X-Requested-With': 'XMLHttpRequest'}
        });
        const data = await response.json();
        if (!response.ok) return notify(data.error || toast.dataset.error);
        if (form.dataset.action === 'cart') {
            const badge = document.querySelector('[data-cart-count]');
            badge.hidden = false;
            badge.textContent = data.cart_count;
            notify(form.dataset.added, true);
        } else if (form.dataset.action === 'save') {
            form.elements.saved.value = data.saved ? '0' : '1';
            button.setAttribute('aria-pressed', data.saved);
            if (!data.saved && document.body.dataset.page === 'saved') {
                form.closest('.product').remove();
                if (!document.querySelector('.product')) {
                    document.querySelector('.products').hidden = true;
                    document.querySelector('.empty').hidden = false;
                }
            }
            notify(data.saved ? form.dataset.saved : form.dataset.removed);
        }
    } catch {
        notify(toast.dataset.error);
    } finally {
        button.disabled = false;
    }
});
window.addEventListener('pageshow', event => {
    if (event.persisted && document.querySelector('.products, .heart, [data-cart-line]')) location.reload();
});

document.querySelectorAll('[data-step]').forEach(button => button.addEventListener('click', () => {
    const input = button.form.elements.quantity;
    if (button.dataset.step === 'up') input.stepUp();
    else input.stepDown();
}));
document.querySelectorAll('[data-password]').forEach(button => button.addEventListener('click', () => {
    const input = document.getElementById(button.dataset.password);
    const visible = input.type === 'text';
    input.type = visible ? 'password' : 'text';
    button.textContent = visible ? button.dataset.show : button.dataset.hide;
}));

const checkout = document.querySelector('#checkout');
if (checkout) {
    function updateFulfillment() {
        const method = checkout.elements.fulfillment_method.value;
        checkout.querySelector('[data-delivery-note]').hidden = method !== 'delivery';
        checkout.querySelectorAll('[data-method]').forEach(field => {
            const selected = field.dataset.method === method;
            field.hidden = !selected;
            field.querySelector('input').disabled = !selected;
            field.querySelector('input').required = selected;
        });
        checkout.querySelectorAll('[data-pickup]').forEach(amount => {
            amount.textContent = method === 'delivery' ? amount.dataset.delivery : amount.dataset.pickup;
        });
    }
    checkout.addEventListener('change', updateFulfillment);
    updateFulfillment();
}

if (location.hash === '#questions') document.querySelector('#questions')?.setAttribute('open', '');
