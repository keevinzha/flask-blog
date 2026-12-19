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
document.querySelectorAll('.covers img').forEach(img => {
  function fallback(){ img.hidden=true; img.nextElementSibling.hidden=false; }
  img.onerror=fallback;
  if(img.complete && !img.naturalWidth) fallback();
});
