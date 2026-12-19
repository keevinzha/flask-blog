const yearField = document.getElementById('finished_year');
for (const toggle of document.querySelectorAll('.book-switch input')) {
  // Clicking the active label should never undo a completed book.
  toggle.closest('label').addEventListener('click', event => {
    const active = toggle.checked ? toggle.previousElementSibling : toggle.nextElementSibling;
    if (event.target === active) event.preventDefault();
  });
  if (yearField) {
    const syncYear = () => {
      yearField.disabled = toggle.checked;
      yearField.parentElement.hidden = toggle.checked;
    };
    syncYear();
    toggle.addEventListener('change', () => {
      syncYear();
      if (!toggle.checked && !yearField.value) yearField.value = yearField.max;
    });
    window.addEventListener('pageshow', syncYear);
  } else {
    toggle.addEventListener('change', () => toggle.form.requestSubmit());
  }
}
