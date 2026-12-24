import { Toss } from './toss.js';

const root = document.querySelector('.decision');
const get = sel => root.querySelector(sel);
const form = get('form');
const stage = get('.stage');
const toss = new Toss(stage.querySelector('canvas'));
const choices = get('#choices');
const add = get('#add');
const skip = get('#skip');
skip.onclick = () => toss.skip?.();
const submit = get('fieldset .throw');
const result = get('dialog');
const limit = 8;
const sides = ['正面', '反面'];
const inputs = () => [...choices.querySelectorAll('input')];

function update() {
  const n = choices.childElementCount;
  const coin = n === 2;
  [...choices.children].forEach((row, i) => {
    const label = row.querySelector('label');
    const field = row.querySelector('input');
    const remove = row.querySelector('button');
    label.textContent = coin ? sides[i] : String(i + 1).padStart(2, '0');
    field.id = label.htmlFor = 'option-' + i;
    field.placeholder = '选项 ' + (i + 1);
    field.setAttribute('aria-label', coin ? sides[i] + '选项' : field.placeholder);
    field.setCustomValidity('');
    remove.hidden = coin;
    remove.setAttribute('aria-label', '删除选项 ' + (i + 1));
  });
  add.disabled = n >= limit;
  add.lastChild.textContent = add.disabled ? '最多 8 项' : '添加选项';
  get('#odds').textContent = coin ? '每项 50%' : 'D' + n + ' · 每项 1/' + n;
  submit.textContent = coin ? '抛硬币' : '掷骰子';
  stage.setAttribute('aria-label', submit.textContent);
  get('#again').textContent = coin ? '再抛一次' : '再掷一次';
  toss.reset(n);
}

function appendChoice() {
  const row = get('#choice').content.firstElementChild.cloneNode(true);
  row.querySelector('button').onclick = () => {
    const next = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    update();
    next.querySelector('input').focus();
  };
  choices.append(row);
}

function reset() {
  choices.replaceChildren();
  appendChoice();
  appendChoice();
  update();
  submit.disabled = false;
}

add.onclick = () => {
  appendChoice();
  update();
  choices.lastElementChild.querySelector('input').focus();
};
form.onreset = reset;
choices.oninput = () => inputs().forEach(input => input.setCustomValidity(''));

// Rejection sampling keeps each option equally likely for any number of faces.
function draw(n) {
  const byte = new Uint8Array(1);
  do crypto.getRandomValues(byte); while (byte[0] >= 256 - 256 % n);
  return byte[0] % n;
}

form.onsubmit = async event => {
  event.preventDefault();
  if (stage.disabled) return;
  const fields = inputs();
  const values = fields.map(field => field.value.trim());
  const blank = values.findIndex(value => !value);
  // A completely empty form can also serve as a plain coin or numbered die.
  if (blank >= 0 && values.some(Boolean)) {
    fields[blank].setCustomValidity(values.length===2 ? '请填好这个选项。' : '请填好这个选项，或删除空白项。');
    fields[blank].reportValidity();
    return;
  }

  const coin = values.length === 2;
  const winner = draw(values.length);
  const face = coin ? sides[winner] : (winner + 1) + ' 号';
  const fieldset = get('fieldset');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  stage.disabled = fieldset.disabled = true;
  const hint = get('header p');
  const original = hint.textContent;
  hint.textContent = '这一刻，你希望它落在哪一面？';
  const action = submit.textContent;
  submit.textContent = '投掷中…';
  skip.hidden = false;
  skip.focus({preventScroll:true});
  try {
    const rect = stage.getBoundingClientRect();
    if (hint.getBoundingClientRect().top < 0 || rect.bottom > innerHeight) {
      stage.scrollIntoView({block:'center', behavior:'instant'});
    }
    await toss.play(winner, reduced);
    const canvas = get('dialog canvas');
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(toss.canvas, 0, 0, canvas.width, canvas.height);
    get('#topic').textContent = get('#question').value.trim() || '投掷结果';
    get('#face').textContent = values[winner] ? face : '';
    get('#winner').textContent = values[winner] || face;
    skip.hidden = true;
    result.showModal();
  } finally {
    skip.hidden = true;
    stage.disabled = fieldset.disabled = false;
    submit.textContent = action;
    hint.textContent = original;
  }
};

get('#again').onclick = () => {
  result.close();
  form.requestSubmit();
};
get('#edit').onclick = () => {
  result.close();
  inputs()[0].focus();
};
get('.close').onclick = () => result.close();
result.addEventListener('close', () => {
  if (!stage.disabled && document.activeElement === document.body) stage.focus({preventScroll:true});
});
reset();
