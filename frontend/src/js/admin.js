(function () {
  var TOKEN_KEY = "codified_admin_id_token";
  var PKCE_KEY = "codified_admin_pkce";
  var RETRY_KEY = "codified_admin_oauth_retry";
  var statusNode = document.getElementById("status");
  var signIn = document.getElementById("sign-in");
  var forgotPassword = document.getElementById("forgot-password");
  var signOut = document.getElementById("sign-out");
  var currentToken = "";

  function say(text) {
    statusNode.textContent = text;
  }

  function isLocal() {
    return location.hostname === "127.0.0.1" || location.hostname === "localhost";
  }

  function redirectUri() {
    return location.origin + "/admin.html";
  }

  function config() {
    return window.CODIFIED_ADMIN || null;
  }

  function base64url(bytes) {
    var text = "";
    for (var i = 0; i < bytes.length; i++) {
      text += String.fromCharCode(bytes[i]);
    }
    return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
  }

  function randomVerifier() {
    var bytes = new Uint8Array(32);
    crypto.getRandomValues(bytes);
    return base64url(bytes);
  }

  function challengeFor(verifier) {
    return crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)).then(function (digest) {
      return base64url(new Uint8Array(digest));
    });
  }

  function tokenPayload(token) {
    try {
      var part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      return JSON.parse(atob(part));
    } catch (error) {
      return null;
    }
  }

  function tokenIsCurrent(token) {
    var payload = tokenPayload(token);
    if (!payload || !payload.exp) {
      return false;
    }
    return payload.exp * 1000 > Date.now() + 60000;
  }

  function storedToken() {
    var token = sessionStorage.getItem(TOKEN_KEY);
    if (!token || !tokenIsCurrent(token)) {
      sessionStorage.removeItem(TOKEN_KEY);
      return "";
    }
    return token;
  }

  function showList(enquiries, more) {
    var body = document.getElementById("enquiry-rows");
    var table = document.getElementById("enquiry-table");
    var empty = document.getElementById("enquiry-empty");
    body.replaceChildren();
    if (!enquiries.length) {
      empty.hidden = false;
      table.hidden = true;
      return;
    }
    empty.hidden = true;
    table.hidden = false;
    enquiries.forEach(function (enquiry) {
      var row = document.createElement("tr");
      ["received", "name", "email", "organisation", "interest"].forEach(function (key) {
        var cell = document.createElement("td");
        cell.textContent = enquiry[key] || "";
        row.appendChild(cell);
      });
      var statusCell = document.createElement("td");
      statusCell.className = "status";
      statusCell.textContent = enquiry.status === "complete" ? "Complete" : "Open";
      row.appendChild(statusCell);
      body.appendChild(row);

      var detail = document.createElement("tr");
      var notesCell = document.createElement("td");
      notesCell.className = "detail";
      notesCell.colSpan = 6;
      var brief = document.createElement("p");
      brief.className = "brief-text";
      brief.textContent = enquiry.message || "";
      notesCell.appendChild(brief);
      if (enquiry.phone) {
        var phone = document.createElement("p");
        phone.className = "quiet-note";
        phone.textContent = enquiry.phone;
        notesCell.appendChild(phone);
      }
      var comments = enquiry.comments || [];
      if (!comments.length) {
        var emptyNote = document.createElement("p");
        emptyNote.className = "quiet-note";
        emptyNote.textContent = "No notes yet.";
        notesCell.appendChild(emptyNote);
      } else {
        var list = document.createElement("ul");
        list.className = "notes";
        comments.forEach(function (note) {
          var item = document.createElement("li");
          item.textContent = (note.at || "") + " — " + (note.text || "");
          list.appendChild(item);
        });
        notesCell.appendChild(list);
      }
      var form = document.createElement("div");
      form.className = "note-form";
      var label = document.createElement("label");
      label.textContent = "Note ";
      var input = document.createElement("input");
      input.type = "text";
      input.maxLength = 500;
      input.setAttribute("aria-label", "Note for this brief");
      label.appendChild(input);
      var add = document.createElement("button");
      add.type = "button";
      add.className = "btn";
      add.textContent = "Add note";
      var toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "btn quiet";
      toggle.textContent = enquiry.status === "complete" ? "Reopen" : "Mark complete";
      add.addEventListener("click", function () {
        saveChange(enquiry.id, { comment: input.value }, add, toggle);
      });
      toggle.addEventListener("click", function () {
        saveChange(enquiry.id, { status: enquiry.status === "complete" ? "open" : "complete" }, add, toggle);
      });
      form.appendChild(label);
      form.appendChild(add);
      form.appendChild(toggle);
      notesCell.appendChild(form);
      detail.appendChild(notesCell);
      body.appendChild(detail);
    });
    if (more) {
      say("Showing the latest 100.");
    }
  }

  function saveChange(id, change, add, toggle) {
    var text = change.comment == null ? "" : String(change.comment);
    if (change.comment != null && !text.trim()) {
      say("Enter a note, or mark the brief complete.");
      return;
    }
    add.disabled = true;
    toggle.disabled = true;
    var headers = { accept: "application/json", "content-type": "application/json" };
    if (currentToken) {
      headers.authorization = "Bearer " + currentToken;
    }
    var payload = { id: id };
    if (change.status) {
      payload.status = change.status;
    }
    if (change.comment != null) {
      payload.comment = text;
    }
    fetch("/api/enquiries/update", { method: "POST", headers: headers, body: JSON.stringify(payload) })
      .then(function (response) {
        return response.json().then(function (body) {
          return { ok: response.ok, status: response.status, body: body };
        });
      })
      .then(function (result) {
        if (result.status === 401) {
          sessionStorage.removeItem(TOKEN_KEY);
          showSignedOut("Sign in to view briefs.");
          return;
        }
        if (!result.ok) {
          add.disabled = false;
          toggle.disabled = false;
          var known = [
            "That brief was not found.",
            "That brief could not be updated.",
            "Enter a shorter note.",
            "Choose a status or enter a note.",
            "That brief already has 20 notes.",
            "That brief could not be read.",
            "That brief is too large."
          ];
          var message = result.body && result.body.message;
          say(known.indexOf(message) >= 0 ? message : "That brief could not be updated.");
          return;
        }
        say("Saved.");
        return loadList(currentToken);
      })
      .catch(function () {
        add.disabled = false;
        toggle.disabled = false;
        say("That brief could not be updated.");
      });
  }

  function loadList(token) {
    currentToken = token || "";
    var headers = { accept: "application/json" };
    if (token) {
      headers.authorization = "Bearer " + token;
    }
    return fetch("/api/enquiries", { headers: headers }).then(function (response) {
      if (response.status === 401) {
        sessionStorage.removeItem(TOKEN_KEY);
        throw new Error("signin");
      }
      if (!response.ok) {
        throw new Error("load");
      }
      return response.json();
    }).then(function (payload) {
      showList(payload.enquiries || [], Boolean(payload.more));
    });
  }

  function showSignedOut(message) {
    signOut.hidden = true;
    signIn.hidden = false;
    forgotPassword.hidden = false;
    if (location.search) {
      history.replaceState({}, "", "admin.html");
    }
    if (message) {
      say(message);
    }
  }

  function markRetry() {
    sessionStorage.setItem(RETRY_KEY, "1");
    try {
      localStorage.setItem(RETRY_KEY, "1");
    } catch (error) {
      return;
    }
  }

  function retryPending() {
    if (sessionStorage.getItem(RETRY_KEY) === "1") {
      return true;
    }
    try {
      return localStorage.getItem(RETRY_KEY) === "1";
    } catch (error) {
      return false;
    }
  }

  function clearRetry() {
    sessionStorage.removeItem(RETRY_KEY);
    try {
      localStorage.removeItem(RETRY_KEY);
    } catch (error) {
      return;
    }
  }

  function writePkceCookie(record) {
    var secure = location.protocol === "https:" ? "; Secure" : "";
    document.cookie = PKCE_KEY + "=" + encodeURIComponent(record) + "; Max-Age=900; Path=/; SameSite=Lax" + secure;
  }

  function readPkceCookie() {
    var prefix = PKCE_KEY + "=";
    var parts = document.cookie ? document.cookie.split("; ") : [];
    for (var i = 0; i < parts.length; i++) {
      if (parts[i].indexOf(prefix) === 0) {
        return decodeURIComponent(parts[i].slice(prefix.length));
      }
    }
    return "";
  }

  function clearPkceCookie() {
    document.cookie = PKCE_KEY + "=; Max-Age=0; Path=/; SameSite=Lax";
  }

  function rememberVerifier(verifier) {
    var record = JSON.stringify({ verifier: verifier, at: Date.now() });
    sessionStorage.setItem(PKCE_KEY, record);
    try {
      localStorage.setItem(PKCE_KEY, record);
    } catch (error) {
      writePkceCookie(record);
      return;
    }
    writePkceCookie(record);
  }

  function takeVerifier() {
    var raw = sessionStorage.getItem(PKCE_KEY) || "";
    if (!raw) {
      try {
        raw = localStorage.getItem(PKCE_KEY) || "";
      } catch (error) {
        raw = "";
      }
    }
    if (!raw) {
      raw = readPkceCookie();
    }
    sessionStorage.removeItem(PKCE_KEY);
    try {
      localStorage.removeItem(PKCE_KEY);
    } catch (error) {
      raw = raw || "";
    }
    clearPkceCookie();
    if (!raw) {
      return "";
    }
    try {
      var parsed = JSON.parse(raw);
      if (!parsed.verifier || Date.now() - parsed.at > 15 * 60 * 1000) {
        return "";
      }
      return parsed.verifier;
    } catch (error) {
      return "";
    }
  }

  function hostedUrl(path, challenge) {
    var settings = config();
    return "https://" + settings.domain + path
      + "?response_type=code"
      + "&client_id=" + encodeURIComponent(settings.clientId)
      + "&redirect_uri=" + encodeURIComponent(redirectUri())
      + "&scope=" + encodeURIComponent("openid email")
      + "&code_challenge_method=S256"
      + "&code_challenge=" + encodeURIComponent(challenge);
  }

  function beginHosted(path) {
    var settings = config();
    if (!settings || !settings.domain || !settings.clientId || !window.crypto || !crypto.subtle) {
      showSignedOut("Sign-in is not set up on this copy of the page.");
      return;
    }
    var verifier = randomVerifier();
    rememberVerifier(verifier);
    challengeFor(verifier).then(function (challenge) {
      location.assign(hostedUrl(path, challenge));
    }).catch(function () {
      showSignedOut("Sign-in did not complete. Try again.");
    });
  }

  function startSignIn() {
    beginHosted("/oauth2/authorize");
  }

  function startForgotPassword() {
    beginHosted("/forgotPassword");
  }

  function finishFailure() {
    if (!retryPending()) {
      markRetry();
      history.replaceState({}, "", "admin.html");
      startSignIn();
      return;
    }
    clearRetry();
    showSignedOut("Sign-in did not complete. Try again.");
  }

  function exchangeCode(code) {
    var settings = config();
    var verifier = takeVerifier();
    if (!settings || !verifier) {
      return Promise.reject(new Error("token"));
    }
    var body = new URLSearchParams();
    body.set("grant_type", "authorization_code");
    body.set("client_id", settings.clientId);
    body.set("code", code);
    body.set("redirect_uri", redirectUri());
    body.set("code_verifier", verifier);
    return fetch("https://" + settings.domain + "/oauth2/token", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: body,
    }).then(function (response) {
      if (!response.ok) {
        throw new Error("token");
      }
      return response.json();
    }).then(function (payload) {
      if (!payload.id_token) {
        throw new Error("token");
      }
      clearRetry();
      sessionStorage.setItem(TOKEN_KEY, payload.id_token);
      history.replaceState({}, "", "admin.html");
      signOut.hidden = false;
      signIn.hidden = true;
      forgotPassword.hidden = true;
      return loadList(payload.id_token).catch(function (error) {
        showSignedOut(error.message === "signin" ? "Sign in to view briefs." : "The brief list could not be loaded.");
      });
    });
  }

  function startSignOut() {
    var settings = config();
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(PKCE_KEY);
    clearRetry();
    try {
      localStorage.removeItem(PKCE_KEY);
    } catch (error) {
      /* Sign-out still continues when storage is blocked. */
    }
    clearPkceCookie();
    if (!settings) {
      location.assign("admin.html");
      return;
    }
    var url = "https://" + settings.domain + "/logout"
      + "?client_id=" + encodeURIComponent(settings.clientId)
      + "&logout_uri=" + encodeURIComponent(redirectUri());
    location.assign(url);
  }

  signIn.addEventListener("click", startSignIn);
  forgotPassword.addEventListener("click", startForgotPassword);
  signOut.addEventListener("click", startSignOut);

  var params = new URLSearchParams(location.search);
  var code = params.get("code");
  if (params.get("error")) {
    showSignedOut("Sign-in did not complete. Try again.");
    return;
  }
  if (code) {
    exchangeCode(code).catch(finishFailure);
    return;
  }

  if (isLocal()) {
    say("This computer is showing briefs saved on this computer. The live site asks you to sign in.");
    loadList("").catch(function () {
      say("The brief list could not be loaded.");
    });
    return;
  }

  var token = storedToken();
  if (token) {
    signOut.hidden = false;
    loadList(token).catch(function (error) {
      showSignedOut(error.message === "signin" ? "Sign in to view briefs." : "The brief list could not be loaded.");
    });
    return;
  }

  signIn.hidden = false;
  forgotPassword.hidden = false;
  if (!config()) {
    say("Sign-in is not set up on this copy of the page.");
  }
}());
