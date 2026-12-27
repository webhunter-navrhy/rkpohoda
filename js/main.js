// Formuláře: demo režim nic neodesílá; ostrý režim posílá na webhunter-admin (typ dopyt/kontakt).
(function () {
  var q = new URLSearchParams(location.search);
  document.querySelectorAll('form.formular').forEach(function (f) {
    var stav = f.querySelector('.formular-stav'), t0 = Date.now();
    if (q.get('nemovitost') && f.elements.zprava && !f.elements.zprava.value) f.elements.zprava.value = 'Mám zájem o nemovitost: ' + q.get('nemovitost');
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      if (f.dataset.odesila === '1' || f.dataset.odeslano === '1') return;
      var hp = f.querySelector('.past input').value;
      if (f.dataset.demo === '1') { stav.textContent = 'Ukázka formuláře: nic se neodesílá. Po spuštění webu přijde zpráva na e-mail kanceláře.'; return; }
      var pole = {};
      f.querySelectorAll('[data-l]').forEach(function (el) { if (el.value) pole[el.dataset.l] = el.value; });
      var btn = f.querySelector('button[type=submit]');
      stav.textContent = 'Odesílám…'; f.dataset.odesila = '1'; if (btn) btn.disabled = true;
      fetch(f.dataset.endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ type: f.dataset.typ, fields: pole, page: location.href, hp: hp, ms: Date.now() - t0 }) })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok && j.ok !== false, j: j }; }); })
        .then(function (r) {
          if (r.ok) { f.reset(); f.dataset.odeslano = '1'; if (btn) btn.textContent = 'Odesláno ✓'; stav.textContent = 'Děkujeme, zpráva je odeslaná a brzy se Vám ozveme. Není potřeba odesílat znovu.'; }
          else stav.textContent = (r.j && r.j.error) || 'Odeslání se nepovedlo. Zkuste to prosím znovu, nebo nám napište e-mailem.';
        }).catch(function () { stav.textContent = 'Odeslání se nepovedlo. Zkuste to prosím znovu, nebo nám napište e-mailem.'; })
        .then(function () { f.dataset.odesila = ''; if (btn && f.dataset.odeslano !== '1') btn.disabled = false; });
    });
  });
})();

(function(){var b=document.querySelector('.menu-btn'),n=document.getElementById('hlavni-menu');if(!b||!n)return;b.addEventListener('click',function(){var o=n.classList.toggle('open');b.setAttribute('aria-expanded',o?'true':'false');});})();
