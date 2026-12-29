'use strict';

(function () {
    const MAX_IMAGE_BYTES = 2 * 1024 * 1024;
    const dismissedRateDeals = new Set();

    function showToast(text) {
        if (!text) return;
        if (typeof notify === 'function') {
            notify(text, false);
            return;
        }
        const toast = document.querySelector('.toast');
        if (!toast) return;
        const span = toast.querySelector('span');
        const link = toast.querySelector('a');
        if (span) span.textContent = text;
        if (link) link.hidden = true;
        toast.hidden = false;
        setTimeout(() => { toast.hidden = true; }, 3200);
    }

    function getCookie(name) {
        const prefix = name + '=';
        const parts = document.cookie ? document.cookie.split(';') : [];
        for (const raw of parts) {
            const cookie = raw.trim();
            if (cookie.startsWith(prefix)) {
                return decodeURIComponent(cookie.slice(prefix.length));
            }
        }
        return '';
    }

    function escapeHtml(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    // 1. Sidebar live search filter
    const filterInput = document.getElementById('chatFilter');
    if (filterInput) {
        const threadEls = Array.from(document.querySelectorAll('.chat-thread'));
        const filterEmpty = document.getElementById('chatFilterEmpty');
        filterInput.addEventListener('input', () => {
            const term = filterInput.value.trim().toLowerCase();
            let visible = 0;
            for (const el of threadEls) {
                const name = (el.querySelector('.chat-thread-name')?.textContent || '').toLowerCase();
                const preview = (el.querySelector('.chat-thread-preview')?.textContent || '').toLowerCase();
                const match = !term || name.includes(term) || preview.includes(term);
                el.hidden = !match;
                if (match) visible += 1;
            }
            if (filterEmpty) filterEmpty.hidden = visible > 0 || !term;
        });
    }

    // Everything below only applies inside an active chat room.
    const chatMain = document.getElementById('chatMain');
    if (!chatMain) return;

    const currentUserId = parseInt(chatMain.dataset.userId || '0', 10);
    const otherUserId = chatMain.dataset.otherUserId || '';
    const messagesUrl = chatMain.dataset.messagesUrl || '';
    const typingUrl = chatMain.dataset.typingUrl || '';
    const checkTypingUrl = chatMain.dataset.checkTypingUrl || '';
    const labelOnline = chatMain.dataset.labelOnline || 'Online';
    const labelTyping = chatMain.dataset.labelTyping || 'typing...';
    const labelTooLarge = chatMain.dataset.labelPhotoTooLarge || 'Image must be 2 MB or smaller.';
    const labelSendError = chatMain.dataset.labelSendError || 'Could not send message. Try again.';
    const labelSelectRating = chatMain.dataset.labelSelectRating || 'Please select a star rating.';
    const labelRateSub = chatMain.dataset.labelRateSub || 'How was';
    const labelViewProduct = chatMain.dataset.labelViewProduct || 'View product';
    const labelOpenLink = chatMain.dataset.labelOpenLink || 'Open link';

    const messagesContainer = document.getElementById('messagesContainer');
    const scrollBtn = document.getElementById('scrollToBottomBtn');
    const chatForm = document.getElementById('chatForm');
    const chatInput = chatForm ? chatForm.querySelector('textarea[name="content"]') : null;
    const chatSendBtn = document.getElementById('chatSendBtn');
    const csrfInput = chatForm ? chatForm.querySelector('input[name="csrfmiddlewaretoken"]') : null;
    const csrfToken = (csrfInput && csrfInput.value) || getCookie('csrftoken');

    const imageInput = document.getElementById('chat-image-input');
    const attachBar = document.getElementById('chatAttachmentBar');
    const attachThumb = document.getElementById('chatAttachmentThumb');
    const attachName = document.getElementById('chatAttachmentName');
    const attachClear = document.getElementById('chatAttachmentClear');
    let previewObjectUrl = null;

    const statusWrap = document.getElementById('chatPartnerStatus');
    const statusDot = document.getElementById('chatStatusDot');
    const statusText = document.getElementById('chatStatusText');
    let partnerIsOnline = Boolean(statusDot && statusDot.classList.contains('is-online'));
    let partnerIsTyping = false;

    function renderStatus() {
        if (!statusWrap || !statusDot || !statusText) return;
        if (partnerIsTyping) {
            statusText.textContent = labelTyping;
            statusDot.classList.remove('is-online');
            statusWrap.classList.add('is-visible');
        } else if (partnerIsOnline) {
            statusText.textContent = labelOnline;
            statusDot.classList.add('is-online');
            statusWrap.classList.add('is-visible');
        } else {
            statusText.textContent = '';
            statusDot.classList.remove('is-online');
            statusWrap.classList.remove('is-visible');
        }
    }

    function scrollToBottom(smooth) {
        if (!messagesContainer) return;
        if (smooth) {
            messagesContainer.scrollTo({ top: messagesContainer.scrollHeight, behavior: 'smooth' });
        } else {
            messagesContainer.scrollTop = messagesContainer.scrollHeight;
        }
    }

    function isNearBottom() {
        if (!messagesContainer) return true;
        return (messagesContainer.scrollHeight - messagesContainer.scrollTop - messagesContainer.clientHeight) < 180;
    }

    function updateScrollBtn() {
        if (!messagesContainer || !scrollBtn) return;
        const distance = messagesContainer.scrollHeight - messagesContainer.scrollTop - messagesContainer.clientHeight;
        scrollBtn.hidden = distance <= 220;
    }

    if (messagesContainer) {
        scrollToBottom(false);
        messagesContainer.addEventListener('scroll', updateScrollBtn, { passive: true });
    }
    if (scrollBtn) {
        scrollBtn.addEventListener('click', () => scrollToBottom(true));
    }

    function resizeInput() {
        if (!chatInput) return;
        chatInput.style.height = '38px';
        const next = Math.min(chatInput.scrollHeight, 120);
        chatInput.style.height = Math.max(38, next) + 'px';
    }

    function formatText(text) {
        let html = escapeHtml(text);
        html = html.replace(/\*([^*\n]+)\*/g, '<strong>$1</strong>');
        html = html.replace(/(https?:\/\/[^\s<]+)/g, (rawUrl) => {
            const clean = rawUrl.replace(/[).,;\]>"']+$/g, '');
            const lower = clean.toLowerCase();
            let label = labelOpenLink;
            if (lower.includes('/item/')) label = labelViewProduct;
            else if (lower.includes('wa.me') || lower.includes('whatsapp')) label = 'WhatsApp';
            return `<a class="chat-link" href="${clean}" target="_blank" rel="noopener noreferrer">${label}</a>`;
        });
        return html.replace(/\n/g, '<br>');
    }

    function getMaxMessageId() {
        let max = 0;
        if (!messagesContainer) return max;
        messagesContainer.querySelectorAll('.msg-row[data-id]').forEach((el) => {
            const id = parseInt(el.getAttribute('data-id') || '0', 10);
            if (!Number.isNaN(id) && id > max) max = id;
        });
        return max;
    }
    let highestMessageId = getMaxMessageId();

    function appendChatMessage(msg, isSentOverride) {
        if (!messagesContainer || !msg || !msg.id) return;
        if (messagesContainer.querySelector(`.msg-row[data-id="${msg.id}"]`)) return;

        const empty = messagesContainer.querySelector('.chat-thread-empty');
        if (empty) empty.remove();

        const isSent = typeof isSentOverride === 'boolean'
            ? isSentOverride
            : (msg.sender_id === currentUserId || Boolean(msg.is_sent));

        const row = document.createElement('div');
        row.className = `msg-row ${isSent ? 'sent' : 'received'}`;
        row.setAttribute('data-id', String(msg.id));

        const bubble = document.createElement('div');
        bubble.className = 'msg-bubble';

        let html = '';
        if (msg.item) {
            const itemImg = msg.item.image ? `<img src="${escapeHtml(msg.item.image)}" alt="">` : '';
            html += `<a class="msg-item-card" href="${escapeHtml(msg.item.url)}">${itemImg}<div class="msg-item-info"><strong>${escapeHtml(msg.item.title || '')}</strong><span>Tsh ${escapeHtml(msg.item.price || '')}</span></div></a>`;
        }
        if (msg.image_url) {
            html += `<a class="msg-photo" href="${escapeHtml(msg.image_url)}" target="_blank" rel="noopener"><img src="${escapeHtml(msg.image_url)}" alt=""></a>`;
        }
        if (msg.content) {
            html += `<div class="msg-text">${formatText(msg.content)}</div>`;
        }

        const isRead = msg.status === 'read';
        const ticks = isSent
            ? `<span class="msg-ticks${isRead ? ' is-read' : ''}">${isRead || msg.status === 'delivered' ? '✓✓' : '✓'}</span>`
            : '';
        html += `<div class="msg-meta"><span>${escapeHtml(msg.timestamp || '')}</span>${ticks}</div>`;

        bubble.innerHTML = html;
        row.appendChild(bubble);
        messagesContainer.appendChild(row);

        const idNum = parseInt(msg.id, 10);
        if (!Number.isNaN(idNum) && idNum > highestMessageId) highestMessageId = idNum;
    }

    // 2. Attachment preview
    function clearAttachment() {
        if (previewObjectUrl) {
            URL.revokeObjectURL(previewObjectUrl);
            previewObjectUrl = null;
        }
        if (imageInput) imageInput.value = '';
        if (attachThumb) attachThumb.removeAttribute('src');
        if (attachName) attachName.textContent = '';
        if (attachBar) attachBar.hidden = true;
    }

    if (imageInput) {
        imageInput.addEventListener('change', () => {
            const file = imageInput.files && imageInput.files[0];
            if (!file) {
                clearAttachment();
                return;
            }
            if (file.size > MAX_IMAGE_BYTES) {
                clearAttachment();
                showToast(labelTooLarge);
                return;
            }
            if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
            previewObjectUrl = URL.createObjectURL(file);
            if (attachThumb) attachThumb.src = previewObjectUrl;
            if (attachName) attachName.textContent = file.name;
            if (attachBar) attachBar.hidden = false;
        });
    }
    if (attachClear) {
        attachClear.addEventListener('click', clearAttachment);
    }

    // 3. Auto-grow textarea, Enter-to-send (fine pointer), typing signal
    let typingTimer = null;
    const isFinePointer = window.matchMedia && window.matchMedia('(pointer: fine)').matches;

    if (chatInput) {
        resizeInput();
        chatInput.addEventListener('input', () => {
            resizeInput();
            if (!typingUrl) return;
            clearTimeout(typingTimer);
            typingTimer = setTimeout(() => {
                fetch(typingUrl, {
                    method: 'POST',
                    headers: {
                        'X-CSRFToken': csrfToken,
                        'Content-Type': 'application/json',
                    },
                    body: '{}',
                }).catch(() => {});
            }, 300);
        });

        chatInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && isFinePointer) {
                e.preventDefault();
                if (chatForm && typeof chatForm.requestSubmit === 'function') {
                    chatForm.requestSubmit();
                } else if (chatForm) {
                    chatForm.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
                }
            }
        });
    }

    // 4. AJAX send
    if (chatForm) {
        chatForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            if (chatSendBtn?.disabled) return;
            const textVal = (chatInput ? chatInput.value : '').trim();
            const hasImage = Boolean(imageInput && imageInput.files && imageInput.files.length > 0);
            if (!textVal && !hasImage) return;

            const formData = new FormData(chatForm);
            if (chatSendBtn) chatSendBtn.disabled = true;
            try {
                const res = await fetch(window.location.href, {
                    method: 'POST',
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest',
                        'X-CSRFToken': csrfToken,
                    },
                    body: formData,
                });
                const data = await res.json();
                if (res.ok && data.status === 'success' && data.message) {
                    appendChatMessage(data.message, true);
                    const inquiryItem = document.getElementById('inquiryItem');
                    if (inquiryItem) {
                        inquiryItem.remove();
                        history.replaceState(null, '', window.location.pathname);
                    }
                    if (chatInput) {
                        chatInput.value = '';
                        resizeInput();
                    }
                    clearAttachment();
                    scrollToBottom(true);
                    updateScrollBtn();
                } else {
                    const firstErr = data && data.errors
                        ? Object.values(data.errors).flat().join(' ')
                        : labelSendError;
                    showToast(firstErr || labelSendError);
                }
            } catch {
                showToast(labelSendError);
            } finally {
                if (chatSendBtn) chatSendBtn.disabled = false;
                if (chatInput && isFinePointer) chatInput.focus();
            }
        });
    }

    // 5. Deal & rating dialogs
    function postJSON(url, body) {
        return fetch(url, {
            method: 'POST',
            headers: {
                'X-CSRFToken': csrfToken,
                'Content-Type': 'application/json',
                'X-Requested-With': 'XMLHttpRequest',
            },
            body: JSON.stringify(body || {}),
        }).then((r) => r.json());
    }

    const dealBtn = document.getElementById('dealHeaderBtn');
    const dealMenu = document.getElementById('dealHeaderMenu');
    if (dealBtn && dealMenu) {
        const closeDealMenu = () => {
            dealMenu.hidden = true;
            dealBtn.setAttribute('aria-expanded', 'false');
        };
        dealBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            const open = dealMenu.hidden;
            dealMenu.hidden = !open;
            dealBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
        });
        dealMenu.addEventListener('click', (e) => e.stopPropagation());
        document.addEventListener('click', closeDealMenu);
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') closeDealMenu();
        });
    }

    const soldModal = document.getElementById('soldQtyModal');
    const soldQtyInput = document.getElementById('soldQtyInput');
    const soldQtyConfirm = document.getElementById('soldQtyConfirm');
    let pendingSoldDealId = null;

    document.querySelectorAll('.js-deal-sold').forEach((btn) => {
        btn.addEventListener('click', () => {
            pendingSoldDealId = btn.dataset.dealId || null;
            const max = parseInt(btn.dataset.max || '1', 10);
            if (soldQtyInput) {
                soldQtyInput.max = String(Math.max(1, max));
                soldQtyInput.min = btn.dataset.min || '1';
                soldQtyInput.value = soldQtyInput.min;
            }
            if (dealMenu) dealMenu.hidden = true;
            if (dealBtn) dealBtn.setAttribute('aria-expanded', 'false');
            if (soldModal && typeof soldModal.showModal === 'function') soldModal.showModal();
        });
    });

    if (soldQtyConfirm) {
        soldQtyConfirm.addEventListener('click', () => {
            if (!pendingSoldDealId || (soldQtyInput && !soldQtyInput.reportValidity())) return;
            const qty = parseInt((soldQtyInput && soldQtyInput.value) || '1', 10);
            postJSON(`/chat/deal/${pendingSoldDealId}/sold/`, { quantity: qty })
                .then((data) => {
                    if (data.error) {
                        showToast(data.error);
                        return;
                    }
                    window.location.reload();
                })
                .catch(() => showToast(labelSendError));
        });
    }

    document.querySelectorAll('.js-deal-not-sold').forEach((btn) => {
        btn.addEventListener('click', () => {
            const dealId = btn.dataset.dealId;
            if (!dealId) return;
            postJSON(`/chat/deal/${dealId}/not-sold/`, {})
                .then((data) => {
                    if (data.error) {
                        showToast(data.error);
                        return;
                    }
                    window.location.reload();
                })
                .catch(() => showToast(labelSendError));
        });
    });

    const rateModal = document.getElementById('rateModal');
    const rateSub = document.getElementById('rateSub');
    const rateComment = document.getElementById('rateComment');
    const rateSubmit = document.getElementById('rateSubmit');
    const openRateBtn = document.getElementById('openRateBtn');
    const starBtns = Array.from(document.querySelectorAll('.rate-star'));
    let selectedStars = 0;
    let rateDealId = rateModal ? (rateModal.dataset.dealId || null) : null;

    function paintStars(count) {
        starBtns.forEach((btn) => {
            const val = parseInt(btn.dataset.v || '0', 10);
            btn.classList.toggle('is-on', val <= count);
            btn.setAttribute('aria-checked', val === count ? 'true' : 'false');
        });
    }

    starBtns.forEach((btn) => {
        const val = parseInt(btn.dataset.v || '0', 10);
        btn.addEventListener('mouseenter', () => paintStars(val));
        btn.addEventListener('click', () => {
            selectedStars = val;
            paintStars(selectedStars);
        });
    });
    const starsWrap = document.getElementById('rateStars');
    if (starsWrap) {
        starsWrap.addEventListener('mouseleave', () => paintStars(selectedStars));
    }

    function openRate(deal) {
        if (!rateModal || !deal || !deal.id) return;
        rateDealId = String(deal.id);
        rateModal.dataset.dealId = rateDealId;
        if (rateSub && deal.item_title) {
            rateSub.textContent = `${labelRateSub} “${deal.item_title}”?`;
        }
        selectedStars = 0;
        paintStars(0);
        if (rateComment) rateComment.value = '';
        if (!rateModal.open && typeof rateModal.showModal === 'function') {
            rateModal.showModal();
        }
    }

    if (rateModal) {
        rateModal.addEventListener('close', () => {
            if (rateDealId) dismissedRateDeals.add(String(rateDealId));
        });
        if (rateModal.dataset.openOnLoad === '1' && rateModal.dataset.dealId) {
            openRate({ id: rateModal.dataset.dealId, item_title: rateModal.dataset.title || '' });
        }
    }

    if (openRateBtn) {
        openRateBtn.addEventListener('click', () => {
            const id = openRateBtn.dataset.dealId;
            if (id) dismissedRateDeals.delete(String(id));
            openRate({ id, item_title: openRateBtn.dataset.title || '' });
        });
    }

    if (rateSubmit) {
        rateSubmit.addEventListener('click', () => {
            if (!rateDealId) return;
            if (!selectedStars) {
                showToast(labelSelectRating);
                return;
            }
            postJSON(`/chat/deal/${rateDealId}/rate/`, {
                rating: selectedStars,
                comment: rateComment ? rateComment.value : '',
            })
                .then((data) => {
                    if (data.error) {
                        showToast(data.error);
                        return;
                    }
                    dismissedRateDeals.add(String(rateDealId));
                    if (rateModal && rateModal.open) rateModal.close();
                    if (openRateBtn) openRateBtn.hidden = true;
                })
                .catch(() => showToast(labelSendError));
        });
    }

    // 6. Real-time polling (messages, read ticks, online, typing)
    function poll() {
        if (messagesUrl) {
            fetch(`${messagesUrl}?last_id=${highestMessageId}`, {
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
            })
                .then((r) => (r.ok ? r.json() : null))
                .then((data) => {
                    if (!data) return;
                    if (Array.isArray(data.messages) && data.messages.length > 0) {
                        const nearBottom = isNearBottom();
                        data.messages.forEach((msg) => appendChatMessage(msg));
                        if (nearBottom) scrollToBottom(true);
                        updateScrollBtn();
                    }
                    if (Array.isArray(data.statuses)) {
                        data.statuses.forEach((st) => {
                            const row = messagesContainer
                                ? messagesContainer.querySelector(`.msg-row.sent[data-id="${st.id}"]`)
                                : null;
                            if (!row) return;
                            const ticks = row.querySelector('.msg-ticks');
                            if (!ticks) return;
                            if (st.status === 'read') {
                                ticks.textContent = '✓✓';
                                ticks.classList.add('is-read');
                            } else if (st.status === 'delivered') {
                                ticks.textContent = '✓✓';
                                ticks.classList.remove('is-read');
                            } else {
                                ticks.textContent = '✓';
                                ticks.classList.remove('is-read');
                            }
                        });
                    }
                    if (data.partner && typeof data.partner.is_online !== 'undefined') {
                        partnerIsOnline = Boolean(data.partner.is_online);
                        renderStatus();
                    }
                    if (
                        data.rating_deal &&
                        data.rating_deal.id &&
                        !dismissedRateDeals.has(String(data.rating_deal.id)) &&
                        rateModal &&
                        !rateModal.open
                    ) {
                        openRate(data.rating_deal);
                    }
                })
                .catch(() => {});
        }

        if (checkTypingUrl && otherUserId) {
            fetch(`${checkTypingUrl}?other_user_id=${encodeURIComponent(otherUserId)}`, {
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
            })
                .then((r) => (r.ok ? r.json() : null))
                .then((data) => {
                    if (!data) return;
                    partnerIsTyping = Boolean(data.is_typing);
                    renderStatus();
                })
                .catch(() => {});
        }
    }

    setInterval(poll, 2500);
})();
