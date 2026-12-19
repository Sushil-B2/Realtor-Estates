// One-time Super Admin setup page (docs/01 section 11.1). No data is stored in the browser.
(function () {
  'use strict';
  var form = document.getElementById('setup-form');
  var result = document.getElementById('result');
  var submit = document.getElementById('submit');

  function show(kind, text) {
    result.className = kind;
    result.textContent = text;
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    submit.disabled = true;
    show('', '');
    var data = {};
    new FormData(form).forEach(function (value, key) { data[key] = String(value); });
    fetch('/api/v1/platform/setup-super-admin', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify(data)
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (response.ok && body && body.ok) {
          form.reset();
          show('ok', body.message || 'The Super Admin is set up.');
          submit.textContent = 'Done';
          return;
        }
        var message = (body && body.error && body.error.message) || 'Something went wrong. Try again.';
        show('err', message);
        submit.disabled = false;
      });
    }).catch(function () {
      show('err', 'No connection. Check the internet and try again.');
      submit.disabled = false;
    });
  });
}());
