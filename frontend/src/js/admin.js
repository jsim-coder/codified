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

  var olderBriefs = document.getElementById("enquiry-older");
  if (olderBriefs) {
    olderBriefs.addEventListener("click", function () {
      loadList(currentToken, olderBriefs.dataset.cursor, true);
    });
  }

  function showList(enquiries, next, append) {
    var body = document.getElementById("enquiry-rows");
    var table = document.getElementById("enquiry-table");
    var empty = document.getElementById("enquiry-empty");
    if (!append) {
      body.replaceChildren();
    }
    if (!append && !enquiries.length) {
      empty.hidden = false;
      table.hidden = true;
      if (olderBriefs) {
        olderBriefs.hidden = true;
      }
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
    if (olderBriefs) {
      olderBriefs.hidden = !next;
      if (next) {
        olderBriefs.dataset.cursor = next;
      }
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

  function loadList(token, cursor, append) {
    currentToken = token || "";
    var headers = { accept: "application/json" };
    if (token) {
      headers.authorization = "Bearer " + token;
    }
    var url = "/api/enquiries";
    if (cursor) {
      url += "?cursor=" + encodeURIComponent(cursor);
    }
    return fetch(url, { headers: headers }).then(function (response) {
      if (response.status === 401) {
        sessionStorage.removeItem(TOKEN_KEY);
        throw new Error("signin");
      }
      if (!response.ok) {
        throw new Error("load");
      }
      return response.json();
    }).then(function (payload) {
      showList(payload.enquiries || [], payload.next || "", Boolean(append));
      if (append || !projectPanel) {
        return null;
      }
      return loadProjects();
    });
  }

  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  var editingSlug = "";
  var draftPictures = [];
  var iconAt = 0;
  var postPanel = document.getElementById("post-panel");
  var postListView = document.getElementById("post-list-view");
  var postEditor = document.getElementById("post-editor");
  var postList = document.getElementById("post-list");
  var postForm = document.getElementById("post-form");
  var postStatus = document.getElementById("post-status");
  var postListStatus = document.getElementById("post-list-status");

  function postSay(text) {
    if (postStatus) {
      postStatus.textContent = text;
    }
    if (postListStatus) {
      postListStatus.textContent = text;
    }
  }

  function shownDate(iso) {
    var parts = String(iso || "").slice(0, 10).split("-");
    if (parts.length !== 3 || !MONTHS[Number(parts[1]) - 1]) {
      return "";
    }
    return Number(parts[2]) + " " + MONTHS[Number(parts[1]) - 1] + " " + parts[0];
  }

  function safePostImage(value) {
    if (typeof value !== "string" || value.indexOf("/media/posts/") !== 0 || value.indexOf("..") !== -1) {
      return "";
    }
    var rest = value.slice("/media/posts/".length);
    if (/^[a-z0-9]+(?:-[a-z0-9]+)*\.(?:jpg|png|webp)$/.test(rest)) {
      return value;
    }
    if (/^[a-z0-9]+(?:-[a-z0-9]+)*\/[0-9]{2}\.(?:jpg|png|webp)$/.test(rest)) {
      return value;
    }
    return "";
  }

  function forgetDraft() {
    draftPictures.forEach(function (picture) {
      if (picture.file && picture.src.indexOf("blob:") === 0) {
        URL.revokeObjectURL(picture.src);
      }
    });
    draftPictures = [];
    iconAt = 0;
  }

  function showArticleList() {
    if (postEditor) {
      postEditor.hidden = true;
    }
    if (postListView) {
      postListView.hidden = false;
    }
  }

  function clearPostForm() {
    editingSlug = "";
    forgetDraft();
    if (postForm) {
      postForm.reset();
    }
    renderPictures();
    document.getElementById("post-submit").textContent = "Publish";
    document.getElementById("post-heading").textContent = "New article";
    document.getElementById("post-hide").hidden = true;
  }

  function loadPosts() {
    if (!postPanel) {
      return Promise.resolve();
    }
    postPanel.hidden = false;
    var headers = { accept: "application/json" };
    if (currentToken) {
      headers.authorization = "Bearer " + currentToken;
    }
    return fetch("/api/admin/posts", { headers: headers }).then(function (response) {
      if (!response.ok) {
        throw new Error("posts");
      }
      return response.json();
    }).then(function (payload) {
      showPosts(payload.articles || []);
    }).catch(function () {
      postSay("The articles could not be loaded.");
    });
  }

  function showPosts(articles) {
    if (!postList) {
      return;
    }
    showArticleList();
    postList.replaceChildren();
    if (!articles.length) {
      postSay("Nothing is published yet.");
    }
    articles.forEach(function (item) {
      if (!item || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(item.slug || "")) {
        return;
      }
      var line = document.createElement("div");
      line.className = item.hidden === "true" ? "admin-article-line is-hidden" : "admin-article-line";
      var row = document.createElement("button");
      row.type = "button";
      row.className = "admin-article-row";
      var thumb = document.createElement("span");
      thumb.className = "admin-thumb";
      var image = safePostImage(item.image);
      if (image) {
        var picture = document.createElement("img");
        picture.alt = "";
        picture.src = image;
        thumb.appendChild(picture);
      }
      var copy = document.createElement("span");
      var title = document.createElement("h2");
      title.textContent = item.title || item.slug;
      var time = document.createElement("time");
      time.dateTime = String(item.created_at || "").slice(0, 10);
      time.textContent = shownDate(item.created_at);
      var preview = document.createElement("p");
      preview.textContent = item.standfirst || "";
      copy.appendChild(title);
      copy.appendChild(time);
      copy.appendChild(preview);
      row.appendChild(thumb);
      row.appendChild(copy);
      row.addEventListener("click", function () {
        startEdit(item);
      });
      var actions = document.createElement("span");
      actions.className = "admin-article-actions";
      var edit = document.createElement("button");
      edit.type = "button";
      edit.className = "btn quiet";
      edit.textContent = "Edit";
      edit.addEventListener("click", function () {
        startEdit(item);
      });
      var hide = document.createElement("button");
      hide.type = "button";
      hide.className = "btn quiet";
      hide.textContent = item.hidden === "true" ? "Show" : "Hide";
      hide.addEventListener("click", function () {
        setArticleHidden(item.slug, item.hidden !== "true");
      });
      actions.appendChild(edit);
      actions.appendChild(hide);
      line.appendChild(row);
      line.appendChild(actions);
      postList.appendChild(line);
    });
  }

  function openNewArticle() {
    clearPostForm();
    postSay("");
    postListView.hidden = true;
    postEditor.hidden = false;
  }

  function flagBox(name, checked, onChange) {
    var label = document.createElement("label");
    var input = document.createElement("input");
    input.type = "checkbox";
    input.checked = checked;
    input.addEventListener("change", function () {
      onChange(input.checked);
    });
    var text = document.createElement("span");
    text.textContent = name;
    label.appendChild(input);
    label.appendChild(text);
    return label;
  }

  function renderPictures() {
    var box = document.getElementById("post-pictures");
    if (!box) {
      return;
    }
    box.replaceChildren();
    draftPictures.forEach(function (picture) {
      var row = document.createElement("div");
      row.className = "picture-row";
      var image = document.createElement("img");
      image.alt = "";
      image.src = picture.src;
      var flags = document.createElement("div");
      flags.className = "picture-flags";
      flags.appendChild(flagBox("Icon", picture.icon, function (checked) {
        draftPictures.forEach(function (item) {
          item.icon = false;
        });
        picture.icon = checked;
        if (checked) {
          picture.hidden = false;
        }
        renderPictures();
      }));
      flags.appendChild(flagBox("Heading", picture.heading, function (checked) {
        draftPictures.forEach(function (item) {
          item.heading = false;
        });
        picture.heading = checked;
        if (checked) {
          picture.hidden = false;
        }
        renderPictures();
      }));
      flags.appendChild(flagBox("Hide", picture.hidden, function (checked) {
        picture.hidden = checked;
        if (checked) {
          picture.icon = false;
          picture.heading = false;
        }
        renderPictures();
      }));
      row.appendChild(image);
      row.appendChild(flags);
      box.appendChild(row);
    });
  }

  var MAX_PICTURE_BYTES = 5000000;
  var MAX_SOURCE_BYTES = 20000000;

  function pictureType(file) {
    var known = { "image/jpeg": true, "image/png": true, "image/webp": true };
    if (file && known[file.type]) {
      return file.type;
    }
    var name = String(file && file.name || "").toLowerCase();
    if (name.endsWith(".png")) {
      return "image/png";
    }
    if (name.endsWith(".webp")) {
      return "image/webp";
    }
    if (name.endsWith(".jpg") || name.endsWith(".jpeg")) {
      return "image/jpeg";
    }
    return "";
  }

  function pictureProblem(file) {
    if (!pictureType(file)) {
      return "Use a JPEG, PNG, or WebP picture.";
    }
    if (file.size > MAX_SOURCE_BYTES) {
      return "That picture is too large to prepare.";
    }
    return "";
  }

  function reducePicture(file) {
    var decode = window.createImageBitmap
      ? createImageBitmap(file, { imageOrientation: "from-image" })
      : new Promise(function (resolve, reject) {
        var url = URL.createObjectURL(file);
        var image = new Image();
        image.onload = function () {
          URL.revokeObjectURL(url);
          resolve(image);
        };
        image.onerror = function () {
          URL.revokeObjectURL(url);
          reject(new Error("That picture could not be read."));
        };
        image.src = url;
      });
    return decode.then(function (source) {
      function closeSource() {
        if (source.close) {
          source.close();
        }
      }
      function encode(width, height, quality) {
        var canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        var context = canvas.getContext("2d");
        if (!context) {
          return Promise.reject(new Error("That picture could not be read."));
        }
        context.drawImage(source, 0, 0, width, height);
        return new Promise(function (resolve, reject) {
          canvas.toBlob(function (blob) {
            if (!blob) {
              reject(new Error("That picture could not be read."));
              return;
            }
            resolve(blob);
          }, "image/jpeg", quality);
        });
      }
      function attempt(edge, quality) {
        var longest = Math.max(source.width, source.height, 1);
        var scale = Math.min(1, edge / longest);
        var width = Math.max(1, Math.round(source.width * scale));
        var height = Math.max(1, Math.round(source.height * scale));
        return encode(width, height, quality).then(function (blob) {
          if (blob.size <= MAX_PICTURE_BYTES) {
            closeSource();
            return new File([blob], "picture.jpg", { type: "image/jpeg" });
          }
          if (quality > 0.55) {
            return attempt(edge, quality - 0.15);
          }
          if (edge > 1280) {
            return attempt(Math.round(edge * 0.75), 0.7);
          }
          closeSource();
          throw new Error("That picture could not be reduced under 5 MB.");
        });
      }
      return attempt(2560, 0.85);
    }).catch(function (error) {
      if (error && error.message === "That picture could not be reduced under 5 MB.") {
        throw error;
      }
      throw new Error("That picture could not be read.");
    });
  }

  function preparePicture(file) {
    var problem = pictureProblem(file);
    if (problem) {
      return Promise.reject(new Error(problem));
    }
    if (file.size <= MAX_PICTURE_BYTES) {
      return Promise.resolve(uploadFile(file));
    }
    return reducePicture(file);
  }

  function uploadFile(file) {
    var contentType = pictureType(file);
    if (file.type === contentType) {
      return file;
    }
    return new File([file], file.name || "picture", { type: contentType });
  }

  function addDraftFiles(files) {
    var room = 8 - draftPictures.length;
    if (room <= 0) {
      postSay("Use up to 8 pictures.");
      return;
    }
    var chosen = Array.prototype.slice.call(files, 0, room);
    if (files.length > room) {
      postSay("Use up to 8 pictures.");
    }
    chosen.forEach(function (file) {
      adoptPicture(file, draftPictures, postSay, renderPictures);
    });
  }

  function startEdit(item) {
    if (!item || !item.slug) {
      postSay("That article could not be opened.");
      return;
    }
    forgetDraft();
    editingSlug = item.slug;
    var pictures = item.pictures || [];
    if (!pictures.length && item.image) {
      pictures = [{ src: item.image, key: String(item.image).replace(/^\//, ""), icon: true, heading: true, hidden: false }];
    }
    pictures.forEach(function (picture) {
      var src = picture.src || picture;
      if (typeof src !== "string" || src.indexOf("/media/posts/") !== 0) {
        return;
      }
      draftPictures.push({
        src: src,
        key: picture.key || src.replace(/^\//, ""),
        file: null,
        icon: Boolean(picture.icon),
        heading: Boolean(picture.heading),
        hidden: Boolean(picture.hidden),
      });
    });
    document.getElementById("post-title").value = item.title || "";
    document.getElementById("post-body").value = item.body || "";
    document.getElementById("post-submit").textContent = "Save";
    document.getElementById("post-heading").textContent = "Update article";
    var hide = document.getElementById("post-hide");
    hide.hidden = false;
    hide.textContent = item.hidden === "true" ? "Show" : "Hide";
    renderPictures();
    postSay("");
    postListView.hidden = true;
    postEditor.hidden = false;
  }

  function setArticleHidden(slug, hidden) {
    var headers = { "content-type": "application/json", accept: "application/json" };
    if (currentToken) {
      headers.authorization = "Bearer " + currentToken;
    }
    fetch("/api/posts/hide", {
      method: "POST",
      headers: headers,
      body: JSON.stringify({ slug: slug, hidden: hidden }),
    }).then(function (response) {
      if (response.status === 401) {
        showSignedOut("Sign in to post an article.");
        return null;
      }
      if (!response.ok) {
        throw new Error("hide");
      }
      if (editingSlug === slug) {
        clearPostForm();
        showArticleList();
      }
      postSay(hidden ? "Hidden." : "Shown.");
      return loadPosts();
    }).catch(function () {
      postSay("That article could not be updated.");
    });
  }

  var editingProject = "";
  var draftProjectPictures = [];
  var projectPanel = document.getElementById("project-panel");
  var projectListView = document.getElementById("project-list-view");
  var projectEditor = document.getElementById("project-editor");
  var projectForm = document.getElementById("project-form");
  var projectStatus = document.getElementById("project-status");
  var projectListStatus = document.getElementById("project-list-status");
  var projectList = document.getElementById("project-list");

  function projectSay(text) {
    if (projectStatus) {
      projectStatus.textContent = text;
    }
    if (projectListStatus) {
      projectListStatus.textContent = text;
    }
  }

  function safeProjectImage(value) {
    if (typeof value !== "string" || value.indexOf("/media/projects/") !== 0 || value.indexOf("..") !== -1) {
      return "";
    }
    var rest = value.slice("/media/projects/".length);
    if (/^[a-z0-9]+(?:-[a-z0-9]+)*\/[0-9]{2}\.(?:jpg|png|webp)$/.test(rest)) {
      return value;
    }
    return "";
  }

  function forgetProjectDraft() {
    draftProjectPictures.forEach(function (picture) {
      if (picture.file && picture.src.indexOf("blob:") === 0) {
        URL.revokeObjectURL(picture.src);
      }
    });
    draftProjectPictures = [];
  }

  function showProjectList() {
    if (projectListView) {
      projectListView.hidden = false;
    }
    if (projectEditor) {
      projectEditor.hidden = true;
    }
  }

  function clearProjectForm() {
    editingProject = "";
    forgetProjectDraft();
    if (projectForm) {
      projectForm.reset();
    }
    renderProjectPictures();
    document.getElementById("project-submit").textContent = "Publish";
    document.getElementById("project-heading").textContent = "New project";
    document.getElementById("project-hide").hidden = true;
  }

  function loadProjects() {
    if (!projectPanel) {
      return Promise.resolve();
    }
    projectPanel.hidden = false;
    var headers = { accept: "application/json" };
    if (currentToken) {
      headers.authorization = "Bearer " + currentToken;
    }
    return fetch("/api/admin/projects", { headers: headers }).then(function (response) {
      if (!response.ok) {
        throw new Error("projects");
      }
      return response.json();
    }).then(function (payload) {
      showProjects(payload.projects || []);
    }).catch(function () {
      projectSay("The projects could not be loaded.");
    });
  }

  function showProjects(projects) {
    if (!projectList) {
      return;
    }
    showProjectList();
    projectList.replaceChildren();
    if (!projects.length) {
      projectSay("Nothing is published yet.");
    }
    projects.forEach(function (item) {
      if (!item || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(item.slug || "")) {
        return;
      }
      var line = document.createElement("div");
      line.className = item.hidden === "true" ? "admin-article-line is-hidden" : "admin-article-line";
      var row = document.createElement("button");
      row.type = "button";
      row.className = "admin-article-row";
      var thumb = document.createElement("span");
      thumb.className = "admin-thumb";
      var image = safeProjectImage(item.image);
      if (image) {
        var picture = document.createElement("img");
        picture.alt = "";
        picture.src = image;
        thumb.appendChild(picture);
      }
      var copy = document.createElement("span");
      var title = document.createElement("h2");
      title.textContent = item.title || item.slug;
      var time = document.createElement("time");
      time.dateTime = String(item.created_at || "").slice(0, 10);
      time.textContent = shownDate(item.created_at);
      var preview = document.createElement("p");
      preview.textContent = item.standfirst || "";
      copy.appendChild(title);
      copy.appendChild(time);
      copy.appendChild(preview);
      row.appendChild(thumb);
      row.appendChild(copy);
      row.addEventListener("click", function () {
        startProjectEdit(item);
      });
      var actions = document.createElement("span");
      actions.className = "admin-article-actions";
      var edit = document.createElement("button");
      edit.type = "button";
      edit.className = "btn quiet";
      edit.textContent = "Edit";
      edit.addEventListener("click", function () {
        startProjectEdit(item);
      });
      var hide = document.createElement("button");
      hide.type = "button";
      hide.className = "btn quiet";
      hide.textContent = item.hidden === "true" ? "Show" : "Hide";
      hide.addEventListener("click", function () {
        setProjectHidden(item.slug, item.hidden !== "true");
      });
      actions.appendChild(edit);
      actions.appendChild(hide);
      line.appendChild(row);
      line.appendChild(actions);
      projectList.appendChild(line);
    });
  }

  function openNewProject() {
    clearProjectForm();
    projectSay("");
    projectListView.hidden = true;
    projectEditor.hidden = false;
  }

  function renderProjectPictures() {
    var box = document.getElementById("project-pictures");
    if (!box) {
      return;
    }
    box.replaceChildren();
    draftProjectPictures.forEach(function (picture) {
      var row = document.createElement("div");
      row.className = "picture-row";
      var image = document.createElement("img");
      image.alt = "";
      image.src = picture.src;
      var flags = document.createElement("div");
      flags.className = "picture-flags";
      flags.appendChild(flagBox("Icon", picture.icon, function (checked) {
        draftProjectPictures.forEach(function (item) {
          item.icon = false;
        });
        picture.icon = checked;
        if (checked) {
          picture.hidden = false;
        }
        renderProjectPictures();
      }));
      flags.appendChild(flagBox("Heading", picture.heading, function (checked) {
        draftProjectPictures.forEach(function (item) {
          item.heading = false;
        });
        picture.heading = checked;
        if (checked) {
          picture.hidden = false;
        }
        renderProjectPictures();
      }));
      flags.appendChild(flagBox("Hide", picture.hidden, function (checked) {
        picture.hidden = checked;
        if (checked) {
          picture.icon = false;
          picture.heading = false;
        }
        renderProjectPictures();
      }));
      row.appendChild(image);
      row.appendChild(flags);
      box.appendChild(row);
    });
  }

  function addProjectFiles(files) {
    var room = 8 - draftProjectPictures.length;
    if (room <= 0) {
      projectSay("Use up to 8 pictures.");
      return;
    }
    var chosen = Array.prototype.slice.call(files, 0, room);
    if (files.length > room) {
      projectSay("Use up to 8 pictures.");
    }
    chosen.forEach(function (file) {
      adoptPicture(file, draftProjectPictures, projectSay, renderProjectPictures);
    });
  }

  var picturesBusy = 0;

  function adoptPicture(file, pictures, say, render) {
    var problem = pictureProblem(file);
    if (problem) {
      say(problem);
      return;
    }
    picturesBusy += 1;
    say("Preparing the picture.");
    preparePicture(file).then(function (ready) {
      if (pictures.length >= 8) {
        say("Use up to 8 pictures.");
        return;
      }
      var picture = {
        src: URL.createObjectURL(ready),
        key: "",
        file: ready,
        icon: false,
        heading: false,
        hidden: false,
      };
      if (!pictures.some(function (item) { return item.icon; })) {
        picture.icon = true;
      }
      if (!pictures.some(function (item) { return item.heading; })) {
        picture.heading = true;
      }
      pictures.push(picture);
      say("");
      render();
    }, function (error) {
      say((error && error.message) || "That picture could not be read.");
    }).then(function () {
      picturesBusy -= 1;
    });
  }

  function startProjectEdit(item) {
    if (!item || !item.slug) {
      projectSay("That project could not be opened.");
      return;
    }
    forgetProjectDraft();
    editingProject = item.slug;
    var pictures = item.pictures || [];
    if (!pictures.length && item.image) {
      pictures = [{ src: item.image, key: String(item.image).replace(/^\//, ""), icon: true, heading: true, hidden: false }];
    }
    pictures.forEach(function (picture) {
      var src = picture.src || picture;
      if (typeof src !== "string" || src.indexOf("/media/projects/") !== 0) {
        return;
      }
      draftProjectPictures.push({
        src: src,
        key: picture.key || src.replace(/^\//, ""),
        file: null,
        icon: Boolean(picture.icon),
        heading: Boolean(picture.heading),
        hidden: Boolean(picture.hidden),
      });
    });
    document.getElementById("project-title").value = item.title || "";
    document.getElementById("project-body").value = item.body || "";
    document.getElementById("project-submit").textContent = "Save";
    document.getElementById("project-heading").textContent = "Update project";
    var hide = document.getElementById("project-hide");
    hide.hidden = false;
    hide.textContent = item.hidden === "true" ? "Show" : "Hide";
    renderProjectPictures();
    projectSay("");
    projectListView.hidden = true;
    projectEditor.hidden = false;
  }

  function setProjectHidden(slug, hidden) {
    var headers = { "content-type": "application/json", accept: "application/json" };
    if (currentToken) {
      headers.authorization = "Bearer " + currentToken;
    }
    fetch("/api/projects/hide", {
      method: "POST",
      headers: headers,
      body: JSON.stringify({ slug: slug, hidden: hidden }),
    }).then(function (response) {
      if (response.status === 401) {
        showSignedOut("Sign in to add a project.");
        return null;
      }
      if (!response.ok) {
        throw new Error("hide");
      }
      if (editingProject === slug) {
        clearProjectForm();
        showProjectList();
      }
      projectSay(hidden ? "Hidden." : "Shown.");
      return loadProjects();
    }).catch(function () {
      projectSay("That project could not be updated.");
    });
  }

  function storePicture(file, purpose) {
    return new Promise(function (resolve, reject) {
      if (!file) {
        resolve("");
        return;
      }
      var headers = { accept: "application/json", "content-type": "application/json" };
      if (currentToken) {
        headers.authorization = "Bearer " + currentToken;
      }
      preparePicture(file).then(function (upload) {
        var contentType = pictureType(upload);
        return fetch("/api/uploads", {
          method: "POST",
          headers: headers,
          body: JSON.stringify({ purpose: purpose, content_type: contentType })
        }).then(function (response) {
          return response.json().then(function (ticket) {
            if (!response.ok || !ticket || !ticket.key) {
              reject(new Error((ticket && ticket.message) || "That picture could not be uploaded."));
              return null;
            }
            if (ticket.upload_url) {
              var form = new FormData();
              var fields = ticket.fields || {};
              Object.keys(fields).forEach(function (name) {
                form.append(name, fields[name]);
              });
              form.append("file", upload);
              return fetch(ticket.upload_url, { method: "POST", body: form }).then(function (uploaded) {
                if (!uploaded.ok) {
                  reject(new Error("That picture could not be uploaded."));
                  return null;
                }
                resolve(ticket.key);
                return null;
              });
            }
            return fetch(ticket.upload_path, {
              method: "PUT",
              headers: { "content-type": contentType },
              body: upload
            }).then(function (uploaded) {
              if (!uploaded.ok) {
                reject(new Error("That picture could not be uploaded."));
                return null;
              }
              resolve(ticket.key);
              return null;
            });
          });
        });
      }).catch(function (error) {
        var message = error && error.message;
        if (
          message === "That picture could not be reduced under 5 MB."
          || message === "That picture is too large to prepare."
          || message === "That picture could not be read."
          || message === "Use a JPEG, PNG, or WebP picture."
        ) {
          reject(error);
          return;
        }
        reject(new Error("That picture could not be uploaded."));
      });
    });
  }

  if (projectForm) {
    document.getElementById("project-new").addEventListener("click", function () {
      openNewProject();
    });
    document.getElementById("project-back").addEventListener("click", function () {
      clearProjectForm();
      showProjectList();
      projectSay("");
    });
    document.getElementById("project-cancel").addEventListener("click", function () {
      clearProjectForm();
      showProjectList();
      projectSay("");
    });
    document.getElementById("project-hide").addEventListener("click", function () {
      if (editingProject) {
        var hidden = document.getElementById("project-hide").textContent === "Hide";
        setProjectHidden(editingProject, hidden);
      }
    });
    document.getElementById("project-add-pictures").addEventListener("click", function () {
      document.getElementById("project-images").click();
    });
    document.getElementById("project-images").addEventListener("change", function (event) {
      addProjectFiles(event.target.files || []);
      event.target.value = "";
    });
    projectForm.addEventListener("submit", function (event) {
      event.preventDefault();
      if (picturesBusy > 0) {
        projectSay("Preparing the picture.");
        return;
      }
      var button = document.getElementById("project-submit");
      button.disabled = true;
      Promise.all(draftProjectPictures.map(function (picture) {
        if (picture.file) {
          return storePicture(picture.file, "project").then(function (key) {
            picture.key = key;
            return picture;
          });
        }
        return Promise.resolve(picture);
      })).then(function (pictures) {
        var payload = {
          title: document.getElementById("project-title").value,
          body: document.getElementById("project-body").value,
          pictures: pictures.filter(function (picture) {
            return picture.key;
          }).map(function (picture) {
            return {
              key: picture.key,
              icon: Boolean(picture.icon) && !picture.hidden,
              heading: Boolean(picture.heading) && !picture.hidden,
              hidden: Boolean(picture.hidden),
            };
          }),
        };
        var url = "/api/projects";
        if (editingProject) {
          payload.slug = editingProject;
          url = "/api/projects/update";
        }
        var headers = { "content-type": "application/json", accept: "application/json" };
        if (currentToken) {
          headers.authorization = "Bearer " + currentToken;
        }
        return fetch(url, { method: "POST", headers: headers, body: JSON.stringify(payload) });
      }).then(function (response) {
        button.disabled = false;
        if (!response) {
          return null;
        }
        if (response.status === 401) {
          showSignedOut("Sign in to add a project.");
          return null;
        }
        return response.json().then(function (payload) {
          if (!response.ok) {
            projectSay(payload.message || "That project could not be saved.");
            return null;
          }
          projectSay(editingProject ? "Saved. The public page can take a minute to show it." : "Published. The public page can take a minute to show it.");
          clearProjectForm();
          showProjectList();
          return loadProjects();
        });
      }).catch(function (error) {
        button.disabled = false;
        projectSay((error && error.message) || "That project could not be saved.");
      });
    });
  }

  if (postForm) {
    document.getElementById("post-new").addEventListener("click", function () {
      openNewArticle();
    });
    document.getElementById("post-back").addEventListener("click", function () {
      clearPostForm();
      showArticleList();
      postSay("");
    });
    document.getElementById("post-cancel").addEventListener("click", function () {
      clearPostForm();
      showArticleList();
      postSay("");
    });
    document.getElementById("post-hide").addEventListener("click", function () {
      if (editingSlug) {
        var hidden = document.getElementById("post-hide").textContent === "Hide";
        setArticleHidden(editingSlug, hidden);
      }
    });
    document.getElementById("post-add-pictures").addEventListener("click", function () {
      document.getElementById("post-images").click();
    });
    document.getElementById("post-images").addEventListener("change", function (event) {
      addDraftFiles(event.target.files || []);
      event.target.value = "";
    });
    postForm.addEventListener("submit", function (event) {
      event.preventDefault();
      if (picturesBusy > 0) {
        postSay("Preparing the picture.");
        return;
      }
      var button = document.getElementById("post-submit");
      button.disabled = true;
      Promise.all(draftPictures.map(function (picture) {
        if (picture.file) {
          return storePicture(picture.file, "post").then(function (key) {
            picture.key = key;
            return picture;
          });
        }
        return Promise.resolve(picture);
      })).then(function (pictures) {
        var payload = {
          title: document.getElementById("post-title").value,
          body: document.getElementById("post-body").value,
          pictures: pictures.filter(function (picture) {
            return picture.key;
          }).map(function (picture) {
            return {
              key: picture.key,
              icon: Boolean(picture.icon) && !picture.hidden,
              heading: Boolean(picture.heading) && !picture.hidden,
              hidden: Boolean(picture.hidden),
            };
          }),
        };
        var url = "/api/posts";
        if (editingSlug) {
          payload.slug = editingSlug;
          url = "/api/posts/update";
        }
        var headers = { "content-type": "application/json", accept: "application/json" };
        if (currentToken) {
          headers.authorization = "Bearer " + currentToken;
        }
        return fetch(url, { method: "POST", headers: headers, body: JSON.stringify(payload) });
      }).then(function (response) {
        button.disabled = false;
        if (!response) {
          return null;
        }
        if (response.status === 401) {
          showSignedOut("Sign in to post an article.");
          return null;
        }
        return response.json().then(function (payload) {
          if (!response.ok) {
            postSay(payload.message || "That article could not be saved.");
            return null;
          }
          postSay(editingSlug ? "Saved. The public page can take a minute to show it." : "Published. The public page can take a minute to show it.");
          clearPostForm();
          showArticleList();
          return loadPosts();
        });
      }).catch(function (error) {
        button.disabled = false;
        postSay((error && error.message) || "That article could not be saved.");
      });
    });
  }

  function showAdminHome() {
    var menu = document.getElementById("admin-menu");
    var home = document.getElementById("admin-home");
    if (menu) {
      menu.hidden = false;
    }
    if (home) {
      home.hidden = false;
    }
    signOut.hidden = false;
    signIn.hidden = true;
    forgotPassword.hidden = true;
  }

  function showSignedOut(message) {
    if ((document.body.dataset.admin || "home") !== "home" && !isLocal()) {
      location.assign("/admin.html");
      return;
    }
    signOut.hidden = true;
    signIn.hidden = false;
    forgotPassword.hidden = false;
    var menu = document.getElementById("admin-menu");
    var home = document.getElementById("admin-home");
    if (menu) {
      menu.hidden = true;
    }
    if (home) {
      home.hidden = true;
    }
    if (postPanel) {
      postPanel.hidden = true;
    }
    if (projectPanel) {
      projectPanel.hidden = true;
    }
    if (location.search) {
      history.replaceState({}, "", location.pathname);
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
    sessionStorage.removeItem("codified_admin_return");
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
      history.replaceState({}, "", "/admin.html");
      showAdminHome();
      return null;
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

  function openPage(token) {
    currentToken = token || "";
    var kind = document.body.dataset.admin || "home";
    if (kind === "home") {
      showAdminHome();
      return Promise.resolve();
    }
    if (kind === "briefs") {
      return loadList(token);
    }
    if (kind === "articles") {
      return loadPosts();
    }
    if (kind === "projects") {
      return loadProjects();
    }
    return Promise.resolve();
  }

  if (!isLocal() && (document.body.dataset.admin || "home") !== "home" && !storedToken()) {
    location.assign("/admin.html");
    return;
  }

  if (isLocal()) {
    openPage("").catch(function () {
      say("The list could not be loaded.");
    });
    return;
  }

  var token = storedToken();
  if (token) {
    signOut.hidden = false;
    openPage(token).catch(function (error) {
      showSignedOut(error.message === "signin" ? "Sign in to view briefs." : "The list could not be loaded.");
    });
    return;
  }

  signIn.hidden = false;
  forgotPassword.hidden = false;
  if (!config()) {
    say("Sign-in is not set up on this copy of the page.");
  }
}());
