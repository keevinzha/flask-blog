const menu = document.querySelector('.menu-button');
function toggleMenu(open) {
  menu.setAttribute('aria-expanded', open);
  if (!open) menu.focus();
}
menu.onclick = () => toggleMenu(menu.getAttribute('aria-expanded') !== 'true');
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    document.querySelector('#book-search-input')?.blur();
    if (menu.getAttribute('aria-expanded') === 'true') toggleMenu(false);
  }
});
document.addEventListener('click', e=>{
  if (!e.target.closest('.bar') && menu.getAttribute('aria-expanded')==='true') toggleMenu(false);
});
document.querySelectorAll('.covers img, .volume img').forEach(img => {
  function fallback() {
    if (!img.complete || img.naturalWidth) return;
    if (img.dataset.coverFallback) {
      img.src = img.dataset.coverFallback;
      delete img.dataset.coverFallback;
      return;
    }
    img.hidden = true;
    const paper = img.nextElementSibling;
    if (paper?.classList.contains('paper')) paper.hidden = false;
  }
  img.onerror = fallback;
  fallback();
});
