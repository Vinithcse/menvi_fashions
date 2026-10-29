(() => {
  const menuToggle = document.getElementById('menuToggle');
  const mainNav = document.getElementById('mainNav');
  const searchToggle = document.getElementById('searchToggle');
  const searchPanel = document.getElementById('searchPanel');
  const toast = document.getElementById('toast');
  const cartCount = document.querySelector('.cart-count');
  let cartItems = 0;
  let toastTimer;

  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add('show');
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => toast.classList.remove('show'), 2300);
  }

  menuToggle?.addEventListener('click', () => {
    const isOpen = mainNav.classList.toggle('open');
    menuToggle.setAttribute('aria-expanded', String(isOpen));
    menuToggle.setAttribute('aria-label', isOpen ? 'Close navigation' : 'Open navigation');
  });

  mainNav?.querySelectorAll('a').forEach(link => link.addEventListener('click', () => {
    mainNav.classList.remove('open');
    menuToggle?.setAttribute('aria-expanded', 'false');
  }));

  searchToggle?.addEventListener('click', () => {
    searchPanel.classList.toggle('open');
    if (searchPanel.classList.contains('open')) searchPanel.querySelector('input')?.focus();
  });

  searchPanel?.addEventListener('submit', event => {
    event.preventDefault();
    const query = searchPanel.querySelector('input')?.value.trim();
    if (query) showToast(`Search UI ready for: ${query}`);
  });

  document.querySelectorAll('.wishlist').forEach(button => button.addEventListener('click', event => {
    event.preventDefault();
    button.classList.toggle('selected');
    button.textContent = button.classList.contains('selected') ? '♥' : '♡';
    showToast(button.classList.contains('selected') ? 'Added to your wishlist' : 'Removed from your wishlist');
  }));

  document.querySelectorAll('.size-row').forEach(row => {
    row.querySelectorAll('button:not(.add-cart)').forEach(button => button.addEventListener('click', () => {
      row.querySelectorAll('button:not(.add-cart)').forEach(size => size.classList.remove('chosen'));
      button.classList.add('chosen');
    }));
  });

  document.querySelectorAll('.add-cart').forEach(button => button.addEventListener('click', event => {
    event.preventDefault();
    const row = button.closest('.size-row');
    const chosenSize = row?.querySelector('.chosen');
    if (row && !chosenSize) {
      showToast('Please select a size first');
      return;
    }
    cartItems += 1;
    if (cartCount) cartCount.textContent = String(cartItems);
    const productName = button.closest('.product-card')?.querySelector('.product-name')?.textContent || 'Product';
    showToast(`${productName} added to cart`);
  }));

  document.getElementById('newsletterForm')?.addEventListener('submit', event => {
    event.preventDefault();
    const emailInput = document.getElementById('newsletterEmail');
    if (emailInput?.checkValidity()) {
      showToast('Thanks for joining the ZENZEE community!');
      emailInput.value = '';
    }
  });
})();
