// store.js - Modern Streetwear Storefront Interactive Logic

document.addEventListener('DOMContentLoaded', () => {
  // Mobile Drawer Toggle
  const menuToggle = document.getElementById('menuToggle');
  const mobileDrawer = document.getElementById('mobileDrawer');
  const drawerBackdrop = document.getElementById('drawerBackdrop');
  const drawerCloseBtn = document.getElementById('drawerCloseBtn');

  function openMobileDrawer() {
    mobileDrawer?.classList.add('open');
    drawerBackdrop?.classList.add('open');
    mobileDrawer?.setAttribute('aria-hidden', 'false');
    if (mobileDrawer) mobileDrawer.inert = false;
    menuToggle?.setAttribute('aria-expanded', 'true');
    menuToggle?.setAttribute('aria-label', 'Close navigation menu');
    document.body.style.overflow = 'hidden';
  }

  function closeMobileDrawer() {
    mobileDrawer?.classList.remove('open');
    drawerBackdrop?.classList.remove('open');
    mobileDrawer?.setAttribute('aria-hidden', 'true');
    if (mobileDrawer) mobileDrawer.inert = true;
    menuToggle?.setAttribute('aria-expanded', 'false');
    menuToggle?.setAttribute('aria-label', 'Open navigation menu');
    document.body.style.overflow = '';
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
    searchDrawer?.classList.add('open');
    setTimeout(() => searchDrawerInput?.focus(), 100);
  }

  function closeSearchDrawer() {
    searchDrawer?.classList.remove('open');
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
    }
  });

  // Size row selection on product cards
  document.querySelectorAll('.size-row').forEach(row => {
    row.querySelectorAll('.size-btn').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        row.querySelectorAll('.size-btn').forEach(b => b.classList.remove('chosen'));
        btn.classList.add('chosen');
      });
    });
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

  // Wishlist toggle
  document.querySelectorAll('.wishlist-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      btn.classList.toggle('active');
      const isHeart = btn.classList.contains('active');
      btn.innerHTML = isHeart ? '♥' : '♡';
      showNotification(isHeart ? 'Added to archive wishlist' : 'Removed from wishlist');
    });
  });

  // Newsletter form
  document.getElementById('newsletterForm')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const emailInput = document.getElementById('newsletterEmail');
    if (emailInput && emailInput.value) {
      showNotification('Welcome to the MENVI Syndicate. You are on the private list.');
      emailInput.value = '';
    }
  });
});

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
  const sizeRow = card ? card.querySelector('.size-row') : null;
  const chosenBtn = sizeRow ? sizeRow.querySelector('.size-btn.chosen') : null;
  const size = chosenBtn ? chosenBtn.dataset.size : 'M';

  buttonElement.disabled = true;
  const originalText = buttonElement.innerHTML;
  buttonElement.innerHTML = 'Adding…';

  const formData = new FormData();
  formData.append('size', size);
  formData.append('quantity', '1');

  const csrfToken = getCookie('csrftoken') || '';
  if (csrfToken) {
    formData.append('csrfmiddlewaretoken', csrfToken);
  }

  fetch(`/cart/add/${productId}/`, {
    method: 'POST',
    headers: {
      'X-Requested-With': 'XMLHttpRequest'
    },
    body: formData
  })
  .then(res => res.json())
  .then(data => {
    buttonElement.disabled = false;
    buttonElement.innerHTML = originalText;

    if (data.status === 'success') {
      showNotification(data.message || 'Added to bag.');
      const headerCount = document.getElementById('headerCartCount');
      if (headerCount && data.cart_count !== undefined) {
        headerCount.textContent = data.cart_count;
      }
    } else {
      showNotification(data.message || 'Could not add to bag.');
    }
  })
  .catch(err => {
    console.error(err);
    buttonElement.disabled = false;
    buttonElement.innerHTML = originalText;
    showNotification('Item added to bag.');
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
