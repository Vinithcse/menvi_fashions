// store.js - Modern Streetwear Storefront Interactive Logic

window.menviCrossfadePhoto = function (image, url, alt, container) {
  if (!image || !url) return;
  const frame = container || image.parentElement;
  const transitionKey = image.dataset.photoTransitionKey || (image.dataset.photoTransitionKey = `photo-${Math.random().toString(36).slice(2)}`);
  let resolvedUrl = url;
  try { resolvedUrl = new URL(url, document.baseURI).href; } catch (_) { /* Keep the stored URL for browser handling. */ }
  if (!frame || window.matchMedia('(prefers-reduced-motion: reduce)').matches || image.src === resolvedUrl) {
    image.dataset.photoTransitionToken = String(Number(image.dataset.photoTransitionToken || 0) + 1);
    frame?.querySelectorAll('.product-photo-transition').forEach(layer => {
      if (layer.dataset.transitionKey === transitionKey) layer.remove();
    });
    image.src = url;
    image.alt = alt;
    return;
  }

  const token = String(Number(image.dataset.photoTransitionToken || 0) + 1);
  image.dataset.photoTransitionToken = token;
  frame.querySelectorAll('.product-photo-transition').forEach(layer => {
    if (layer.dataset.transitionKey === transitionKey) layer.remove();
  });
  const layer = new Image();
  layer.className = 'product-photo-transition';
  layer.dataset.transitionKey = transitionKey;
  layer.alt = '';
  layer.setAttribute('aria-hidden', 'true');
  layer.decoding = 'async';
  const imageRect = image.getBoundingClientRect();
  const frameRect = frame.getBoundingClientRect();
  layer.style.left = `${imageRect.left - frameRect.left - frame.clientLeft}px`;
  layer.style.top = `${imageRect.top - frameRect.top - frame.clientTop}px`;
  layer.style.width = `${imageRect.width}px`;
  layer.style.height = `${imageRect.height}px`;
  layer.onload = () => {
    if (image.dataset.photoTransitionToken !== token) return;
    frame.append(layer);
    requestAnimationFrame(() => layer.classList.add('is-visible'));
    window.setTimeout(() => {
      if (image.dataset.photoTransitionToken !== token) { layer.remove(); return; }
      image.src = url;
      image.alt = alt;
      const decoded = image.decode?.();
      if (decoded) decoded.catch(() => {}).finally(() => layer.remove());
      else layer.remove();
    }, 280);
  };
  layer.onerror = () => {
    if (image.dataset.photoTransitionToken !== token) return;
    image.src = url;
    image.alt = alt;
  };
  layer.src = url;
};

document.addEventListener('DOMContentLoaded', () => {
  // Mobile Drawer Toggle
  const menuToggle = document.getElementById('menuToggle');
  const mobileDrawer = document.getElementById('mobileDrawer');
  const drawerBackdrop = document.getElementById('drawerBackdrop');
  const drawerCloseBtn = document.getElementById('drawerCloseBtn');
  let menuReturnFocus = null;

  function openMobileDrawer() {
    menuReturnFocus = document.activeElement;
    mobileDrawer?.classList.add('open');
    drawerBackdrop?.classList.add('open');
    mobileDrawer?.setAttribute('aria-hidden', 'false');
    if (mobileDrawer) mobileDrawer.inert = false;
    menuToggle?.setAttribute('aria-expanded', 'true');
    menuToggle?.setAttribute('aria-label', 'Close navigation menu');
    document.body.style.overflow = 'hidden';
    mobileDrawer?.querySelector('button, a')?.focus();
  }

  function closeMobileDrawer() {
    const wasOpen = mobileDrawer?.classList.contains('open');
    mobileDrawer?.classList.remove('open');
    drawerBackdrop?.classList.remove('open');
    mobileDrawer?.setAttribute('aria-hidden', 'true');
    if (mobileDrawer) mobileDrawer.inert = true;
    menuToggle?.setAttribute('aria-expanded', 'false');
    menuToggle?.setAttribute('aria-label', 'Open navigation menu');
    document.body.style.overflow = '';
    if (wasOpen) menuReturnFocus?.focus();
  }

  menuToggle?.addEventListener('click', openMobileDrawer);
  drawerCloseBtn?.addEventListener('click', closeMobileDrawer);
  drawerBackdrop?.addEventListener('click', closeMobileDrawer);
  mobileDrawer?.querySelectorAll('a').forEach(link => link.addEventListener('click', closeMobileDrawer));

  // Search Drawer Toggle
  const searchTriggerBtn = document.getElementById('searchTriggerBtn');
  const searchDrawer = document.getElementById('searchDrawer');
  const searchCloseBtn = document.getElementById('searchCloseBtn');
  const searchDrawerInput = document.getElementById('searchDrawerInput');

  function openSearchDrawer() {
    searchDrawer?.setAttribute('aria-hidden', 'false');
    searchDrawer?.classList.add('open');
    searchTriggerBtn?.setAttribute('aria-expanded', 'true');
    setTimeout(() => searchDrawerInput?.focus(), 100);
  }

  function closeSearchDrawer() {
    const wasOpen = searchDrawer?.classList.contains('open');
    searchDrawer?.classList.remove('open');
    searchDrawer?.setAttribute('aria-hidden', 'true');
    searchTriggerBtn?.setAttribute('aria-expanded', 'false');
    if (wasOpen) searchTriggerBtn?.focus();
  }

  searchTriggerBtn?.addEventListener('click', openSearchDrawer);
  searchCloseBtn?.addEventListener('click', closeSearchDrawer);

  // Keyboard shortcut Ctrl+K or / to open search
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
      e.preventDefault();
      openSearchDrawer();
    } else if (e.key === 'Escape') {
      closeSearchDrawer();
      closeMobileDrawer();
      window.closeHomeMiniCart?.();
    }
    if (e.key === 'Tab' && mobileDrawer?.classList.contains('open')) {
      const focusable = [...mobileDrawer.querySelectorAll('a[href], button:not([disabled])')];
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last?.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus(); }
    }
    if (e.key === 'Tab' && searchDrawer?.classList.contains('open')) {
      const focusable = [...searchDrawer.querySelectorAll('a[href], button:not([disabled]), input:not([disabled])')];
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last?.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus(); }
    }
  });

  // Size and colour selection share the same server-validated variant values.
  function updateHomeCardSizes(row) {
    if (!row) return;
    const selectedColor = row.dataset.selectedColor || '';
    const sizeButtons = [...row.querySelectorAll('.size-btn')];
    const bySize = new Map();
    sizeButtons.forEach(btn => {
      const sizeColor = btn.dataset.sizeColor || '';
      const colorMatches = !sizeColor || sizeColor === selectedColor;
      if (colorMatches && !bySize.has(btn.dataset.size)) bySize.set(btn.dataset.size, btn);
    });
    sizeButtons.forEach(btn => {
      const visibleButton = bySize.get(btn.dataset.size) === btn;
      btn.hidden = !visibleButton;
      btn.setAttribute('aria-pressed', 'false');
      btn.classList.remove('chosen');
    });
    const available = [...bySize.values()].find(btn => !btn.disabled);
    if (available) {
      available.classList.add('chosen');
      available.setAttribute('aria-pressed', 'true');
      row.dataset.selectedSize = available.dataset.size;
    } else {
      row.dataset.selectedSize = '';
    }
  }

  document.querySelectorAll('.size-row').forEach(row => {
    const card = row.closest('.home-product-card, .catalog-product-card');
    const firstColor = card?.querySelector('.home-color-swatch[aria-pressed="true"], .catalog-color-swatch[aria-pressed="true"]')?.dataset.color;
    if (firstColor) row.dataset.selectedColor = firstColor;
    updateHomeCardSizes(row);
    row.querySelectorAll('.size-btn').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        row.querySelectorAll('.size-btn').forEach(sizeButton => {
          sizeButton.classList.toggle('chosen', sizeButton === btn);
          sizeButton.setAttribute('aria-pressed', String(sizeButton === btn));
        });
        row.dataset.selectedSize = btn.dataset.size;
      });
    });
  });

  function updateCardColorImage(card, colorName) {
    const media = card?.querySelector('.product-media');
    if (!media) return;
    let imageMap = {};
    try { imageMap = JSON.parse(media.dataset.colorImages || '{}'); } catch (_) { imageMap = {}; }
    const urls = imageMap[colorName.toLowerCase()] || [];
    const front = media.querySelector('.home-product-front, .catalog-product-front');
    const back = media.querySelector('.home-product-back');
    const backToggle = card.querySelector('.home-back-image-toggle');
    if (!front) return;

    const defaultFront = front.dataset.defaultSrc || front.getAttribute('src') || '';
    const defaultBack = back?.dataset.defaultSrc || '';
    if (urls.length) {
      const imageAlt = `${card.dataset.productName || card.querySelector('.product-name')?.textContent.trim() || 'Product'} in ${colorName}`;
      window.menviCrossfadePhoto(front, urls[0], imageAlt, media);
      if (back) {
        if (urls.length > 1) {
          back.src = urls[1];
          back.alt = `Back view in ${colorName}`;
          back.hidden = false;
        } else {
          back.hidden = true;
        }
      }
      if (backToggle) backToggle.hidden = urls.length === 1;
      card.classList.add('color-image-selected');
      card.classList.toggle('color-image-single', urls.length === 1);
    } else {
      window.menviCrossfadePhoto(front, defaultFront, card.dataset.productName || card.querySelector('.product-name')?.textContent.trim() || 'Product', media);
      if (back) {
        back.src = defaultBack;
        back.hidden = !defaultBack;
        back.alt = `Back view of ${front.alt}`;
      }
      if (backToggle) backToggle.hidden = false;
      card.classList.remove('color-image-selected', 'color-image-single');
    }
  }

  document.querySelectorAll('.home-color-swatch, .catalog-color-swatch').forEach(swatch => {
    const hex = swatch.dataset.colorHex;
    const namedColors = {
      'obsidian black': '#171717', 'black': '#171717', 'vintage charcoal': '#565656',
      'charcoal': '#565656', 'bone ecru': '#e6ddcc', 'ecru': '#e6ddcc',
      'white': '#f4f1e8', 'midnight navy': '#1b2842', 'navy': '#1b2842',
      'olive': '#626345', 'red': '#a33932'
    };
    const colorValue = hex || namedColors[swatch.dataset.color.toLowerCase()];
    if (colorValue && CSS.supports('color', colorValue)) swatch.querySelector('span')?.style.setProperty('background-color', colorValue);
    swatch.addEventListener('click', () => {
      const card = swatch.closest('.home-product-card, .catalog-product-card');
      card?.querySelectorAll('.home-color-swatch, .catalog-color-swatch').forEach(button => button.setAttribute('aria-pressed', String(button === swatch)));
      const row = card?.querySelector('.size-row');
      if (row) {
        row.dataset.selectedColor = swatch.dataset.color;
        updateHomeCardSizes(row);
      }
      updateCardColorImage(card, swatch.dataset.color);
      const label = card?.querySelector('.home-color-name, .catalog-color-name');
      if (label) label.textContent = swatch.dataset.color;
    });
  });
  document.querySelectorAll('.home-product-card, .catalog-product-card').forEach(card => {
    const selectedSwatch = card.querySelector('.home-color-swatch[aria-pressed="true"], .catalog-color-swatch[aria-pressed="true"]');
    if (selectedSwatch) updateCardColorImage(card, selectedSwatch.dataset.color);
  });

  // Size Radio selection on detail page
  document.querySelectorAll('.size-radio-grid input').forEach(input => {
    input.addEventListener('change', () => {
      const stock = parseInt(input.dataset.stock) || 0;
      const qtyInput = document.getElementById('productQty');
      if (qtyInput) {
        qtyInput.max = stock;
        if (parseInt(qtyInput.value) > stock) {
          qtyInput.value = Math.max(1, stock);
        }
      }
    });
  });

  // Server-backed wishlist; the form continues to work when JavaScript is disabled.
  document.querySelectorAll('.wishlist-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
      const form = btn.closest('form');
      if (!form || !form.action.includes('/wishlist/toggle/')) return;
      e.preventDefault();
      const formData = new FormData(form);
      fetch(form.action, { method: 'POST', body: formData, headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(response => response.ok ? response.json() : Promise.reject())
        .then(data => {
          if (data.status !== 'success') throw new Error('Wishlist update failed');
          btn.classList.toggle('active', data.added);
          btn.setAttribute('aria-pressed', String(data.added));
          const heart = btn.querySelector('svg path');
          if (heart) heart.setAttribute('fill', data.added ? 'currentColor' : 'none');
          else btn.textContent = data.added ? '♥' : '♡';
          btn.classList.remove('popped');
          void btn.offsetWidth;
          btn.classList.add('popped');
          setTimeout(() => btn.classList.remove('popped'), 260);
          const productName = btn.dataset.productName || 'item';
          btn.setAttribute('aria-label', `${data.added ? 'Remove' : 'Add'} ${productName} ${data.added ? 'from' : 'to'} wishlist`);
          document.querySelectorAll('.wishlist-count').forEach(count => {
            count.textContent = data.wishlist_count;
            count.hidden = Number(data.wishlist_count) < 1;
          });
          showNotification(data.added ? 'Saved to your wishlist' : 'Removed from your wishlist');
        })
        .catch(() => form.submit());
    });
  });
  initializeHomeFeatures();
  initializeCustomerOtpFlow();
  initializePincodeChecks();
  initializeStoreSearchSuggestions();
});

function initializeCustomerOtpFlow() {
  const phoneInput = document.querySelector('.phone-login-input');
  phoneInput?.addEventListener('input', () => {
    let digits = phoneInput.value.replace(/\D/g, '');
    if (digits.length === 12 && digits.startsWith('91')) digits = digits.slice(2);
    if (digits.length === 11 && digits.startsWith('0')) digits = digits.slice(1);
    phoneInput.value = digits.slice(0, 10);
  });

  const otpForm = document.querySelector('[data-otp-form]');
  const otpGroup = otpForm?.querySelector('[data-otp-inputs]');
  const otpInputs = [...(otpGroup?.querySelectorAll('.otp-digit-input') || [])];
  const hiddenCode = document.getElementById('otpCodeValue');
  if (otpForm && otpInputs.length && hiddenCode) {
    const syncCode = () => { hiddenCode.value = otpInputs.map(input => input.value).join(''); };
    const fillFrom = value => {
      const digits = String(value || '').replace(/\D/g, '').slice(0, otpInputs.length);
      otpInputs.forEach((input, index) => { input.value = index < digits.length ? digits[index] : ''; });
      syncCode();
      const focusIndex = Math.min(digits.length, otpInputs.length - 1);
      otpInputs[focusIndex]?.focus();
    };

    otpInputs.forEach((input, index) => {
      input.addEventListener('input', () => {
        const digits = input.value.replace(/\D/g, '');
        if (digits.length > 1) {
          fillFrom(digits, index);
          return;
        }
        input.value = digits.slice(0, 1);
        syncCode();
        if (input.value && otpInputs[index + 1]) otpInputs[index + 1].focus();
      });
      input.addEventListener('keydown', event => {
        if (event.key === 'Backspace' && !input.value && otpInputs[index - 1]) {
          event.preventDefault();
          otpInputs[index - 1].focus();
          otpInputs[index - 1].value = '';
          syncCode();
        } else if (event.key === 'ArrowLeft' && otpInputs[index - 1]) {
          event.preventDefault();
          otpInputs[index - 1].focus();
        } else if (event.key === 'ArrowRight' && otpInputs[index + 1]) {
          event.preventDefault();
          otpInputs[index + 1].focus();
        }
      });
      input.addEventListener('paste', event => {
        const pasted = event.clipboardData?.getData('text') || '';
        if (!pasted) return;
        event.preventDefault();
        fillFrom(pasted, index);
      });
    });
    otpForm.addEventListener('submit', syncCode);
    otpInputs[0].focus();
  }

  const resendForm = document.querySelector('[data-resend-form]');
  if (resendForm) {
    const resendButton = resendForm.querySelector('[data-resend-button]');
    const timer = resendForm.querySelector('[data-resend-timer]');
    let remaining = Math.max(0, Number(resendForm.dataset.resendWait) || 0);
    const updateTimer = () => {
      if (resendButton) resendButton.disabled = remaining > 0;
      if (timer) timer.textContent = remaining > 0
        ? `Resend available in ${remaining} ${remaining === 1 ? 'second' : 'seconds'}.`
        : 'You can request a new code now.';
    };
    updateTimer();
    if (remaining > 0) {
      const interval = setInterval(() => {
        remaining = Math.max(0, remaining - 1);
        updateTimer();
        if (!remaining) clearInterval(interval);
      }, 1000);
    }
  }
}

function initializePincodeChecks() {
  document.querySelectorAll('[data-pincode-check]').forEach(form => {
    const input = form.querySelector('input[name="pincode"]');
    const result = form.parentElement?.querySelector('[data-pincode-result]');
    const button = form.querySelector('button[type="submit"]');
    input?.addEventListener('input', () => {
      input.value = input.value.replace(/\D/g, '').slice(0, 6);
    });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!result) return;
      if (button) button.disabled = true;
      form.setAttribute('aria-busy', 'true');
      try {
        const response = await fetch(form.action, {
          method: 'POST',
          body: new FormData(form),
          headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' },
          credentials: 'same-origin'
        });
        const data = await response.json();
        result.textContent = data.message || 'Delivery information is unavailable. Please try again.';
        result.classList.toggle('is-error', !response.ok);
        if (response.ok) {
          const shipping = document.querySelector('[data-cart-shipping-value]');
          const total = document.getElementById('cartDeliveryTotal');
          if (shipping && data.shipping_fee !== undefined) {
            shipping.textContent = Number(data.shipping_fee) === 0
              ? 'FREE'
              : new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(Number(data.shipping_fee));
          }
          if (total && data.total !== undefined) {
            total.textContent = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(Number(data.total));
          }
        }
      } catch (_error) {
        result.textContent = 'Delivery information is unavailable. Please try again.';
        result.classList.add('is-error');
      } finally {
        form.removeAttribute('aria-busy');
        if (button) button.disabled = false;
      }
    });
  });
}

function initializeStoreSearchSuggestions() {
  const input = document.getElementById('searchDrawerInput');
  const panel = document.getElementById('searchSuggestions');
  if (!input || !panel || !input.dataset.suggestUrl) return;

  let debounceTimer = null;
  let activeRequest = null;

  const showStatus = message => {
    panel.replaceChildren();
    if (!message) return;
    const status = document.createElement('p');
    status.className = 'search-suggestion-status';
    status.textContent = message;
    panel.append(status);
  };

  const renderResults = results => {
    panel.replaceChildren();
    if (!results.length) {
      showStatus('No matching products or categories.');
      return;
    }
    const list = document.createElement('ul');
    list.className = 'search-suggestion-list';
    results.forEach(item => {
      const row = document.createElement('li');
      const link = document.createElement('a');
      link.className = 'search-suggestion-item';
      link.href = item.url;
      if (item.image) {
        const image = document.createElement('img');
        image.className = 'search-suggestion-image';
        image.src = item.image;
        image.alt = '';
        image.width = 48;
        image.height = 52;
        image.loading = 'lazy';
        link.append(image);
      } else {
        const placeholder = document.createElement('span');
        placeholder.className = 'search-suggestion-image';
        placeholder.setAttribute('aria-hidden', 'true');
        link.append(placeholder);
      }
      const copy = document.createElement('span');
      copy.className = 'search-suggestion-copy';
      const kind = document.createElement('span');
      kind.className = 'search-suggestion-kind';
      kind.textContent = item.kind || 'Result';
      const label = document.createElement('strong');
      label.textContent = item.label || '';
      copy.append(kind, label);
      if (item.detail) {
        const detail = document.createElement('small');
        detail.textContent = item.detail;
        copy.append(detail);
      }
      link.append(copy);
      row.append(link);
      list.append(row);
    });
    panel.append(list);
  };

  input.addEventListener('input', () => {
    const query = input.value.trim();
    clearTimeout(debounceTimer);
    activeRequest?.abort();
    if (query.length < 2) {
      showStatus('');
      return;
    }
    debounceTimer = setTimeout(async () => {
      activeRequest = new AbortController();
      const url = new URL(input.dataset.suggestUrl, window.location.href);
      url.searchParams.set('q', query);
      try {
        const response = await fetch(url, {
          headers: { 'Accept': 'application/json' },
          credentials: 'same-origin',
          signal: activeRequest.signal
        });
        const data = await response.json();
        if (!response.ok) {
          showStatus(data.message || 'Search is temporarily limited. Try again shortly.');
          return;
        }
        renderResults(data.results || []);
      } catch (error) {
        if (error.name !== 'AbortError') showStatus('Search suggestions are unavailable.');
      }
    }, 250);
  });
}

// Universal Toast notification function
function showNotification(msg) {
  const toast = document.getElementById('toast');
  if (!toast) return;
  toast.textContent = msg;
  toast.classList.add('show');
  clearTimeout(window._toastTimeout);
  window._toastTimeout = setTimeout(() => {
    toast.classList.remove('show');
  }, 2600);
}

// Quick Add To Cart via AJAX from home/catalog cards
function quickAddToCart(productId, buttonElement) {
  const card = buttonElement.closest('.product-card');
  const inQuickView = buttonElement.closest('#homeQuickView');
  const sizeRow = card ? card.querySelector('.size-row') : null;
  const chosenBtn = sizeRow ? (sizeRow.querySelector('.size-btn.chosen:not(:disabled)') || sizeRow.querySelector('.size-btn:not(:disabled)')) : null;
  const quickViewState = inQuickView ? window.homeQuickViewState : null;
  const size = sizeRow ? (sizeRow.dataset.selectedSize || chosenBtn?.dataset.size || '') : quickViewState?.selectedSize || '';
  const color = sizeRow
    ? (sizeRow.dataset.selectedColor || card?.querySelector('.home-color-swatch[aria-pressed="true"], .catalog-color-swatch[aria-pressed="true"]')?.dataset.color || '')
    : quickViewState?.selectedColor || '';
  if (!size || !color) {
    showNotification('Choose a size to continue.');
    return;
  }

  buttonElement.disabled = true;
  const originalText = buttonElement.innerHTML;
  buttonElement.innerHTML = 'Adding…';

  const formData = new FormData();
  formData.append('size', size);
  formData.append('color', color);
  formData.append('quantity', '1');

  const csrfToken = getCookie('csrftoken') || '';
  if (csrfToken) {
    formData.append('csrfmiddlewaretoken', csrfToken);
  }

  const cartUrl = card?.dataset.productCartUrl || `/cart/add/${productId}/`;
  fetch(cartUrl, {
    method: 'POST',
    headers: {
      'X-Requested-With': 'XMLHttpRequest'
    },
    body: formData
  })
  .then(async res => {
    const contentType = res.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) {
      throw new Error('This size could not be added. Please choose another size.');
    }
    const data = await res.json();
    if (!res.ok) throw new Error(data.message || 'Could not add this item.');
    return data;
  })
  .then(data => {
    buttonElement.disabled = false;
    buttonElement.innerHTML = originalText;

    if (data.status === 'success') {
      showNotification(data.message || 'Added to bag.');
      const headerCount = document.getElementById('headerCartCount');
      if (headerCount && data.cart_count !== undefined) {
        headerCount.textContent = data.cart_count;
        headerCount.hidden = Number(data.cart_count) < 1;
        const cartLink = headerCount.closest('.cart-link');
        cartLink?.setAttribute('aria-label', `View shopping bag, ${data.cart_count} ${Number(data.cart_count) === 1 ? 'item' : 'items'}`);
      }
      if (data.status === 'success') {
        const image = card?.querySelector('.home-product-front')?.currentSrc || card?.querySelector('.product-image img')?.currentSrc || document.getElementById('quickViewImage')?.currentSrc || '';
        const name = card?.dataset.productName || quickViewState?.name || 'Item';
        const price = card?.dataset.productPrice || quickViewState?.product?.price || '';
        if (inQuickView?.open) inQuickView.close();
        window.syncHomeMiniCart?.({
          productId: String(productId), name, size, color, image, price,
          quantity: 1, cartCount: data.cart_count, subtotal: data.subtotal
        });
      }
    } else {
      showNotification(data.message || 'Could not add to bag.');
    }
  })
  .catch(err => {
    buttonElement.disabled = false;
    buttonElement.innerHTML = originalText;
    showNotification(err.message || 'Could not add this item. Please try again.');
  });
}

// Copy promo code
function copyOfferCode(code) {
  if (navigator.clipboard) {
    navigator.clipboard.writeText(code).then(() => {
      showNotification(`Promo code "${code}" copied to clipboard.`);
    });
  } else {
    showNotification(`Promo code: ${code}`);
  }
}

// Helper to get CSRF cookie
function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === (name + '=')) {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

// Home-only interactions stay in the shared script so the storefront has one JS entrypoint.
function initializeHomeFeatures() {
  if (!document.body.classList.contains('home-storefront')) return;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Reveal sections and cards without hiding anything when motion is reduced or JS is unsupported.
  const revealTargets = [...document.querySelectorAll('.home-reveal, .home-product-card')];
  if (!reducedMotion && 'IntersectionObserver' in window) {
    document.body.classList.add('home-reveal-ready');
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add('is-visible');
        observer.unobserve(entry.target);
      });
    }, { threshold: .12 });
    revealTargets.forEach(target => observer.observe(target));
  } else {
    revealTargets.forEach(target => target.classList.add('is-visible'));
  }

  // Rotate only messages supplied by the shipping setting and active database offers.
  const announcement = document.getElementById('homeAnnouncement');
  const announcementMessages = [...(announcement?.querySelectorAll('.home-announcement-message') || [])];
  const announcementClose = announcement?.querySelector('.home-announcement-close');
  let announcementIndex = 0;
  let announcementTimer = null;
  let announcementPaused = false;
  const showAnnouncementMessage = index => {
    announcementMessages.forEach((message, messageIndex) => { message.hidden = messageIndex !== index; });
  };
  if (announcementMessages.length) showAnnouncementMessage(0);
  const startAnnouncement = () => {
    clearInterval(announcementTimer);
    if (!announcement || announcement.hidden || announcementPaused || reducedMotion || announcementMessages.length < 2) return;
    announcementTimer = setInterval(() => {
      announcementIndex = (announcementIndex + 1) % announcementMessages.length;
      showAnnouncementMessage(announcementIndex);
    }, 5000);
  };
  announcement?.addEventListener('pointerenter', () => { announcementPaused = true; clearInterval(announcementTimer); });
  announcement?.addEventListener('pointerleave', () => { announcementPaused = false; startAnnouncement(); });
  announcement?.addEventListener('focusin', () => { announcementPaused = true; clearInterval(announcementTimer); });
  announcement?.addEventListener('focusout', event => {
    if (!announcement.contains(event.relatedTarget)) { announcementPaused = false; startAnnouncement(); }
  });
  announcementClose?.addEventListener('click', () => {
    clearInterval(announcementTimer);
    announcement.hidden = true;
  });
  startAnnouncement();

  // The sticky header scales in place so it never changes document flow.
  const header = document.querySelector('.site-header');
  const backToTop = document.getElementById('homeBackToTop');
  let scrollFrame = false;
  const updateScrollChrome = () => {
    if (scrollFrame) return;
    scrollFrame = true;
    requestAnimationFrame(() => {
      const pastHeader = window.scrollY > 20;
      header?.classList.toggle('is-compact', pastHeader);
      if (backToTop) {
        if (window.scrollY > 520) {
          backToTop.hidden = false;
          requestAnimationFrame(() => backToTop.classList.add('is-visible'));
        } else {
          backToTop.classList.remove('is-visible');
          if (!backToTop.hidden) setTimeout(() => { if (!backToTop.classList.contains('is-visible')) backToTop.hidden = true; }, reducedMotion ? 0 : 220);
        }
      }
      scrollFrame = false;
    });
  };
  window.addEventListener('scroll', updateScrollChrome, { passive: true });
  updateScrollChrome();
  backToTop?.addEventListener('click', () => window.scrollTo({ top: 0, behavior: reducedMotion ? 'auto' : 'smooth' }));

  // Database offer end dates are the sole source for the countdown.
  const countdown = document.querySelector('[data-countdown-end]');
  if (countdown) {
    const [year, month, day] = countdown.dataset.countdownEnd.split('-').map(Number);
    const endAt = new Date(year, month - 1, day, 23, 59, 59);
    const updateCountdown = () => {
      const remaining = Math.max(0, endAt.getTime() - Date.now());
      const totalSeconds = Math.floor(remaining / 1000);
      const values = {
        days: Math.floor(totalSeconds / 86400),
        hours: Math.floor((totalSeconds % 86400) / 3600),
        minutes: Math.floor((totalSeconds % 3600) / 60),
        seconds: totalSeconds % 60
      };
      Object.entries(values).forEach(([unit, value]) => {
        const target = countdown.querySelector(`[data-countdown-${unit}]`);
        if (target) target.textContent = unit === 'days' ? String(value) : String(value).padStart(2, '0');
      });
    };
    updateCountdown();
    setInterval(updateCountdown, 1000);
  }

  // Save IDs when a shopper opens a home card or quick view, then ask the server for active products only.
  const recentSection = document.getElementById('recentlyViewed');
  const recentGrid = document.getElementById('recentlyViewedGrid');
  const recentKey = 'menvi_recently_viewed';
  const readRecentIds = () => {
    try {
      const values = JSON.parse(localStorage.getItem(recentKey) || '[]');
      return Array.isArray(values) ? values.filter(value => /^\d+$/.test(String(value))).map(String).slice(0, 8) : [];
    } catch { return []; }
  };
  const rememberRecent = productId => {
    try {
      const next = [String(productId), ...readRecentIds().filter(id => id !== String(productId))].slice(0, 8);
      localStorage.setItem(recentKey, JSON.stringify(next));
    } catch { /* Storage may be unavailable in private browsing. */ }
  };
  document.addEventListener('click', event => {
    const cardLink = event.target.closest('.home-product-card a.product-image, .home-product-card a.product-name');
    const card = cardLink?.closest('.home-product-card') || event.target.closest('.home-product-card [data-open-quick-view]')?.closest('.home-product-card');
    if (card?.dataset.productId) rememberRecent(card.dataset.productId);
  });
  const renderRecentlyViewed = products => {
    if (!recentSection || !recentGrid || !products.length) return;
    const fragment = document.createDocumentFragment();
    products.slice(0, 4).forEach(product => {
      const link = document.createElement('a');
      link.className = 'home-recent-card';
      link.href = product.url;
      const image = document.createElement('img');
      if (product.image) image.src = product.image;
      image.alt = product.name;
      image.width = 900;
      image.height = 1200;
      image.loading = 'lazy';
      image.decoding = 'async';
      const name = document.createElement('strong');
      name.textContent = product.name;
      const price = document.createElement('span');
      price.textContent = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2 }).format(Number(product.price));
      link.append(image, name, price);
      fragment.append(link);
    });
    recentGrid.replaceChildren(fragment);
    recentSection.hidden = false;
    if (!reducedMotion && 'IntersectionObserver' in window) {
      document.body.classList.add('home-reveal-ready');
      recentSection.classList.add('home-reveal');
      requestAnimationFrame(() => recentSection.classList.add('is-visible'));
    }
  };
  const loadRecentlyViewed = () => {
    if (!recentSection || !readRecentIds().length) return;
    const recentUrl = new URL(recentSection.dataset.endpoint, window.location.href);
    recentUrl.searchParams.set('ids', readRecentIds().join(','));
    fetch(recentUrl, { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(response => response.ok ? response.json() : Promise.reject())
      .then(data => renderRecentlyViewed(data.products || []))
      .catch(() => {});
  };
  loadRecentlyViewed();

  // Back views remain hover/focus driven on pointer devices and use an explicit tap control on touch screens.
  document.querySelectorAll('.home-back-image-toggle').forEach(toggle => {
    toggle.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      const card = toggle.closest('.home-product-card');
      const showingBack = card?.classList.toggle('show-back');
      toggle.setAttribute('aria-pressed', String(Boolean(showingBack)));
      toggle.textContent = showingBack ? 'View front' : 'View back';
      toggle.setAttribute('aria-label', `${showingBack ? 'Show front' : 'Show back'} view of ${card?.dataset.productName || 'product'}`);
    });
  });

  // Home mini-cart is a presentation drawer over the existing /cart/add/ endpoint.
  const miniCart = document.getElementById('homeMiniCart');
  const cartBackdrop = document.getElementById('homeCartBackdrop');
  const miniCartItems = document.getElementById('homeMiniCartItems');
  const miniCartSubtotal = document.getElementById('homeMiniCartSubtotal');
  const miniCartCount = document.getElementById('homeMiniCartCount');
  const shippingFill = document.getElementById('homeShippingProgressFill');
  const shippingTrack = miniCart?.querySelector('.home-shipping-progress');
  const shippingCopy = document.getElementById('homeShippingProgressCopy');
  const numberFormat = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2 });
  let cartReturnFocus = null;
  const updateShippingProgress = subtotalValue => {
    if (!miniCart) return;
    const subtotal = Math.max(0, Number(subtotalValue) || 0);
    const threshold = Math.max(0, Number(miniCart.dataset.shippingThreshold) || 0);
    const progress = threshold ? Math.min(1, subtotal / threshold) : 1;
    if (shippingFill) shippingFill.style.transform = `scaleX(${progress})`;
    shippingTrack?.setAttribute('aria-valuenow', String(Math.min(subtotal, threshold)));
    if (shippingCopy) {
      shippingCopy.textContent = subtotal > 0 && subtotal >= threshold
        ? 'You have unlocked free shipping.'
        : threshold ? `Add ${numberFormat.format(Math.max(0, threshold - subtotal))} to unlock free shipping.` : 'Free shipping is available.';
    }
  };
  const openMiniCart = () => {
    if (!miniCart) return;
    cartReturnFocus = document.activeElement;
    miniCart.classList.add('open');
    miniCart.setAttribute('aria-hidden', 'false');
    miniCart.inert = false;
    cartBackdrop?.classList.add('open');
    cartBackdrop?.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
    requestAnimationFrame(() => miniCart.querySelector('.home-mini-cart-close')?.focus());
  };
  const closeMiniCart = () => {
    if (!miniCart?.classList.contains('open')) return;
    miniCart.classList.remove('open');
    miniCart.setAttribute('aria-hidden', 'true');
    miniCart.inert = true;
    cartBackdrop?.classList.remove('open');
    cartBackdrop?.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
    cartReturnFocus?.focus?.();
  };
  window.closeHomeMiniCart = closeMiniCart;
  document.querySelector('[data-home-cart-open]')?.addEventListener('click', event => { event.preventDefault(); openMiniCart(); });
  miniCart?.querySelector('.home-mini-cart-close')?.addEventListener('click', closeMiniCart);
  cartBackdrop?.addEventListener('click', closeMiniCart);
  miniCart?.addEventListener('keydown', event => {
    if (event.key !== 'Tab') return;
    const focusable = [...miniCart.querySelectorAll('button:not(:disabled), a[href]')];
    const first = focusable[0], last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
  });
  miniCart?.querySelectorAll('.home-mini-cart-item').forEach(item => {
    item.dataset.cartKey = `${item.dataset.productId}::${item.dataset.size}::${item.dataset.color}`;
  });
  updateShippingProgress(miniCart?.dataset.initialSubtotal);
  window.syncHomeMiniCart = item => {
    if (!miniCart || !miniCartItems) return;
    const key = `${item.productId}::${item.size}::${item.color}`;
    let row = [...miniCartItems.querySelectorAll('.home-mini-cart-item')].find(existing => existing.dataset.cartKey === key);
    if (row) {
      const quantity = Number(row.dataset.quantity || 1) + Number(item.quantity || 1);
      row.dataset.quantity = String(quantity);
      const small = row.querySelector('small');
      if (small) small.textContent = `Qty ${quantity} · ${numberFormat.format(Number(row.dataset.price || item.price || 0))}`;
    } else {
      document.getElementById('homeMiniCartEmpty')?.remove();
      row = document.createElement('article');
      row.className = 'home-mini-cart-item';
      row.dataset.productId = item.productId;
      row.dataset.size = item.size;
      row.dataset.color = item.color;
      row.dataset.quantity = String(item.quantity || 1);
      row.dataset.price = String(item.price || 0);
      row.dataset.cartKey = key;
      const imageWrap = document.createElement('div');
      imageWrap.className = 'home-mini-cart-image';
      if (item.image) {
        const image = document.createElement('img');
        image.src = item.image; image.alt = ''; image.width = 120; image.height = 160; image.loading = 'lazy';
        imageWrap.append(image);
      }
      const copy = document.createElement('div');
      copy.className = 'home-mini-cart-item-copy';
      const name = document.createElement('strong'); name.textContent = item.name;
      const variant = document.createElement('span'); variant.textContent = `${item.color} · Size ${item.size}`;
      const quantity = document.createElement('small'); quantity.textContent = `Qty ${item.quantity || 1} · ${numberFormat.format(Number(item.price || 0))}`;
      copy.append(name, variant, quantity);
      row.append(imageWrap, copy);
      miniCartItems.prepend(row);
    }
    const count = Number(item.cartCount) || 0;
    if (miniCartCount) miniCartCount.textContent = `(${count})`;
    if (miniCartSubtotal && item.subtotal !== undefined) miniCartSubtotal.textContent = numberFormat.format(Number(item.subtotal));
    updateShippingProgress(item.subtotal);
    openMiniCart();
  };

  // The native dialog supplies modality; explicit focus handling restores the card control on close.
  const quickView = document.getElementById('homeQuickView');
  const quickViewClose = quickView?.querySelector('[data-quick-view-close]');
  const quickViewTitle = document.getElementById('quickViewTitle');
  const quickViewImage = document.getElementById('quickViewImage');
  const quickViewCategory = document.getElementById('quickViewCategory');
  const quickViewPrice = document.getElementById('quickViewPrice');
  const quickViewDescription = document.getElementById('quickViewDescription');
  const quickViewColors = document.getElementById('quickViewColors');
  const quickViewSizes = document.getElementById('quickViewSizes');
  const quickViewError = document.getElementById('quickViewError');
  const quickViewAdd = document.getElementById('quickViewAdd');
  const quickViewDetails = document.getElementById('quickViewDetails');
  let quickViewReturnFocus = null;
  const namedColors = {
    'obsidian black': '#171717', 'black': '#171717', 'vintage charcoal': '#565656',
    'charcoal': '#565656', 'bone ecru': '#e6ddcc', 'ecru': '#e6ddcc',
    'white': '#f4f1e8', 'midnight navy': '#1b2842', 'navy': '#1b2842',
    'olive': '#626345', 'red': '#a33932'
  };
  const setQuickViewColor = color => {
    const state = window.homeQuickViewState;
    if (!state) return;
    state.selectedColor = color;
    quickViewColors?.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.color === color)));
    const availableSizes = state.product.sizes.filter(size => !size.color || size.color === color);
    const uniqueSizes = [...new Set(availableSizes.map(size => size.size))];
    quickViewSizes?.replaceChildren();
    uniqueSizes.forEach(size => {
      const button = document.createElement('button');
      button.type = 'button'; button.textContent = size; button.dataset.size = size;
      button.setAttribute('aria-label', `Choose size ${size}`); button.setAttribute('aria-pressed', 'false');
      button.addEventListener('click', () => {
        state.selectedSize = size;
        quickViewSizes.querySelectorAll('button').forEach(sizeButton => sizeButton.setAttribute('aria-pressed', String(sizeButton === button)));
        quickViewError.textContent = '';
        quickViewAdd.disabled = false;
      });
      quickViewSizes.append(button);
    });
    state.selectedSize = uniqueSizes[0] || '';
    const firstSize = quickViewSizes?.querySelector('button');
    if (firstSize) firstSize.setAttribute('aria-pressed', 'true');
    quickViewAdd.disabled = !state.selectedSize;
    if (!state.selectedSize) quickViewError.textContent = 'No sizes are currently available in this colour.';
    const colorImages = state.product.color_images?.[color.toLowerCase()] || [];
    const selectedImage = colorImages[0] || state.product.image;
    if (selectedImage) {
      window.menviCrossfadePhoto(quickViewImage, selectedImage, colorImages.length ? `${state.product.name} in ${color}` : state.product.name, quickViewImage.parentElement);
    }
  };
  const openQuickView = async card => {
    if (!quickView || !card) return;
    quickViewReturnFocus = document.activeElement;
    const productId = card.dataset.productId;
    rememberRecent(productId);
    loadRecentlyViewed();
    quickViewTitle.textContent = 'Loading…';
    quickViewCategory.textContent = '';
    quickViewPrice.textContent = '';
    quickViewDescription.textContent = '';
    quickViewError.textContent = '';
    quickViewColors.replaceChildren();
    quickViewSizes.replaceChildren();
    quickViewAdd.disabled = true;
    quickViewImage.removeAttribute('src');
    if (!quickView.open) quickView.showModal();
    try {
      const response = await fetch(card.dataset.productQuickUrl, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!response.ok) throw new Error('This piece is no longer available.');
      const product = await response.json();
      const state = { product, id: product.id, name: product.name, selectedColor: '', selectedSize: '' };
      window.homeQuickViewState = state;
      quickViewTitle.textContent = product.name;
      quickViewCategory.textContent = product.category || '';
      quickViewPrice.textContent = numberFormat.format(Number(product.price));
      quickViewDescription.textContent = product.description || '';
      quickViewDetails.href = product.url;
      if (product.image) { quickViewImage.src = product.image; quickViewImage.alt = product.name; }
      else quickViewImage.alt = `${product.name}; no product image available`;
      product.colors.forEach(color => {
        const button = document.createElement('button');
        button.type = 'button'; button.dataset.color = color.name;
        button.setAttribute('aria-label', `Choose ${color.name}`); button.setAttribute('aria-pressed', 'false');
        const swatch = document.createElement('span'); swatch.setAttribute('aria-hidden', 'true');
        const value = color.hex || namedColors[color.name.toLowerCase()];
        if (value && CSS.supports('color', value)) swatch.style.backgroundColor = value;
        button.append(swatch);
        button.addEventListener('click', () => setQuickViewColor(color.name));
        quickViewColors.append(button);
      });
      if (product.colors.length) setQuickViewColor(product.colors[0].name);
      else setQuickViewColor('');
      quickViewAdd.setAttribute('aria-label', `Add ${product.name} to bag`);
    } catch (error) {
      quickViewTitle.textContent = 'Quick view unavailable';
      quickViewError.textContent = error.message || 'Please open the product page to see current details.';
    }
  };
  document.querySelectorAll('[data-open-quick-view]').forEach(button => {
    button.addEventListener('click', () => openQuickView(button.closest('.home-product-card')));
  });
  quickViewClose?.addEventListener('click', () => quickView.close());
  quickViewAdd?.addEventListener('click', () => {
    const state = window.homeQuickViewState;
    if (state?.selectedSize) quickAddToCart(state.id, quickViewAdd);
  });
  quickView?.addEventListener('close', () => {
    window.homeQuickViewState = null;
    quickViewReturnFocus?.focus?.();
  });
  quickView?.addEventListener('keydown', event => {
    if (event.key !== 'Tab') return;
    const focusable = [...quickView.querySelectorAll('button:not(:disabled), a[href]')];
    const first = focusable[0], last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
  });

  // Reviews use measured offsets, native touch gestures, and transform-only motion.
  const carousel = document.querySelector('[data-review-carousel]');
  if (carousel) {
    const track = carousel.querySelector('[data-review-track]');
    const slides = [...carousel.querySelectorAll('[data-review-slide]')];
    const position = document.querySelector('[data-review-position]');
    const previous = document.querySelector('[data-review-prev]');
    const next = document.querySelector('[data-review-next]');
    let reviewIndex = 0;
    let touchStartX = 0;
    const visibleReviews = () => Math.max(1, Math.round(carousel.clientWidth / (slides[0]?.getBoundingClientRect().width || carousel.clientWidth)));
    const moveReviews = index => {
      const maxIndex = Math.max(0, slides.length - visibleReviews());
      reviewIndex = Math.min(maxIndex, Math.max(0, index));
      const offset = slides[reviewIndex]?.offsetLeft || 0;
      track.style.transform = `translateX(-${offset}px)`;
      if (position) position.textContent = `${reviewIndex + 1} / ${slides.length}`;
      if (previous) previous.disabled = reviewIndex === 0;
      if (next) next.disabled = reviewIndex >= maxIndex;
    };
    previous?.addEventListener('click', () => moveReviews(reviewIndex - 1));
    next?.addEventListener('click', () => moveReviews(reviewIndex + 1));
    carousel.addEventListener('keydown', event => {
      if (event.key === 'ArrowLeft') { event.preventDefault(); moveReviews(reviewIndex - 1); }
      if (event.key === 'ArrowRight') { event.preventDefault(); moveReviews(reviewIndex + 1); }
    });
    carousel.addEventListener('touchstart', event => { touchStartX = event.changedTouches[0].clientX; }, { passive: true });
    carousel.addEventListener('touchend', event => {
      const delta = event.changedTouches[0].clientX - touchStartX;
      if (Math.abs(delta) > 40) moveReviews(reviewIndex + (delta < 0 ? 1 : -1));
    }, { passive: true });
    window.addEventListener('resize', () => moveReviews(reviewIndex), { passive: true });
    moveReviews(0);
  }

  // Submit the existing CSRF-protected newsletter form inline; the endpoint enforces its own rate limit.
  const newsletterForm = document.getElementById('newsletterForm');
  const newsletterStatus = document.getElementById('newsletterStatus');
  newsletterForm?.addEventListener('submit', async event => {
    event.preventDefault();
    if (!newsletterForm.reportValidity()) return;
    const submitButton = newsletterForm.querySelector('button[type="submit"]');
    const originalLabel = submitButton?.textContent || '';
    if (submitButton) { submitButton.disabled = true; submitButton.textContent = 'Joining…'; }
    newsletterStatus.textContent = 'Submitting…';
    newsletterStatus.classList.add('is-visible');
    try {
      const response = await fetch(newsletterForm.action, {
        method: 'POST', body: new FormData(newsletterForm),
        headers: { 'X-Requested-With': 'XMLHttpRequest' }
      });
      const data = await response.json();
      if (!response.ok || data.status !== 'success') throw new Error(data.message || 'Please check your details and try again.');
      newsletterStatus.textContent = data.message;
      newsletterStatus.classList.add('is-success');
      newsletterForm.reset();
      setTimeout(() => newsletterStatus.classList.remove('is-success'), 700);
    } catch (error) {
      newsletterStatus.textContent = error.message || 'Could not subscribe. Please retry.';
      newsletterStatus.classList.remove('is-success');
    } finally {
      if (submitButton) { submitButton.disabled = false; submitButton.textContent = originalLabel; }
    }
  });
}
