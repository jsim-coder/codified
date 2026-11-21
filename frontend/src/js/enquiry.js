(function () {
  var form = document.getElementById("enquiry-form");
  if (!form) {
    return;
  }
  var note = document.getElementById("enquiry-note");
  var button = form.querySelector("button[type='submit']");
  var sending = false;
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (!button || !note || sending) {
      return;
    }
    sending = true;
    button.disabled = true;
    note.textContent = "";
    var interest = "";
    var chosen = form.querySelector("input[name='interest']:checked");
    if (chosen) {
      interest = chosen.value;
    }
    var payload = {
      name: form.name.value,
      email: form.email.value,
      organisation: form.organisation.value,
      phone: form.phone.value,
      interest: interest,
      message: form.message.value,
      company_website: form.company_website.value
    };
    fetch("/api/enquiries", {
      method: "POST",
      headers: {"content-type": "application/json"},
      body: JSON.stringify(payload)
    }).then(function (response) {
      var type = response.headers.get("content-type") || "";
      if (type.indexOf("application/json") === -1) {
        note.textContent = "We could not save that brief. Please try again.";
        return;
      }
      return response.json().then(function (body) {
        note.textContent = (body && body.message) || "We could not save that brief. Please try again.";
        if (response.ok) {
          form.reset();
        }
      }, function () {
        note.textContent = "We could not save that brief. Please try again.";
      });
    }).catch(function () {
      note.textContent = "We could not save that brief. Please try again.";
    }).then(function () {
      sending = false;
      button.disabled = false;
    });
  });
})();
