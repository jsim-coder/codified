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
    document.getElementById("post-remove").hidden = true;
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
        startEdit(item.slug);
      });
      postList.appendChild(row);
    });
  }

  function openNewArticle() {
    clearPostForm();
    postSay("");
    postListView.hidden = true;
    postEditor.hidden = false;
  }

  function renderPictures() {
    var box = document.getElementById("post-pictures");
    if (!box) {
      return;
    }
    box.replaceChildren();
    draftPictures.forEach(function (picture, index) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = index === iconAt ? "picture-choice is-icon" : "picture-choice";
      var image = document.createElement("img");
      image.alt = "";
      image.src = picture.src;
      var caption = document.createElement("span");
      caption.textContent = index === iconAt ? "Icon" : "";
      var remove = document.createElement("span");
      remove.className = "picture-remove";
      remove.textContent = "Remove";
      button.appendChild(image);
      button.appendChild(caption);
      button.appendChild(remove);
      button.addEventListener("click", function (event) {
        if (event.target === remove) {
          if (picture.file && picture.src.indexOf("blob:") === 0) {
            URL.revokeObjectURL(picture.src);
          }
          draftPictures.splice(index, 1);
          if (iconAt >= draftPictures.length) {
            iconAt = 0;
          }
          renderPictures();
          return;
        }
        iconAt = index;
        renderPictures();
      });
      box.appendChild(button);
    });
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
      draftPictures.push({ src: URL.createObjectURL(file), key: "", file: file });
    });
    renderPictures();
  }

  function orderedPictures() {
    if (!draftPictures.length) {
      return [];
    }
    var icon = draftPictures[iconAt] || draftPictures[0];
    return [icon].concat(draftPictures.filter(function (picture) {
      return picture !== icon;
    }));
  }

  function startEdit(slug) {
    fetch("/api/posts/" + slug, { headers: { accept: "application/json" } }).then(function (response) {
      if (!response.ok) {
        throw new Error("post");
      }
      return response.json();
    }).then(function (payload) {
      var item = payload.article;
      if (!item) {
        postSay("That article was not found.");
        return;
      }
      forgetDraft();
      editingSlug = slug;
      var paths = item.images && item.images.length ? item.images : (item.image ? [item.image] : []);
      paths.forEach(function (src) {
        if (typeof src === "string" && src.indexOf("/media/posts/") === 0) {
          draftPictures.push({ src: src, key: src.replace(/^\//, ""), file: null });
        }
      });
      iconAt = 0;
      document.getElementById("post-title").value = item.title || "";
      document.getElementById("post-body").value = item.body || "";
      document.getElementById("post-submit").textContent = "Save";
      document.getElementById("post-heading").textContent = "Update article";
      document.getElementById("post-remove").hidden = false;
      renderPictures();
      postSay("");
      postListView.hidden = true;
      postEditor.hidden = false;
    }).catch(function () {
      postSay("That article could not be opened.");
    });
  }

  function removePost(slug) {
    var headers = { "content-type": "application/json", accept: "application/json" };
    if (currentToken) {
      headers.authorization = "Bearer " + currentToken;
    }
    fetch("/api/posts/delete", {
      method: "POST",
      headers: headers,
      body: JSON.stringify({ slug: slug }),
    }).then(function (response) {
      if (response.status === 401) {
        showSignedOut("Sign in to post an article.");
        return null;
      }
      if (!response.ok) {
        throw new Error("delete");
      }
      if (editingSlug === slug) {
        clearPostForm();
        showArticleList();
      }
      postSay("Removed.");
      return loadPosts();
    }).catch(function () {
      postSay("That article could not be removed.");
    });
  }

  var editingProject = "";
  var projectPanel = document.getElementById("project-panel");
  var projectForm = document.getElementById("project-form");
  var projectStatus = document.getElementById("project-status");
  var projectList = document.getElementById("project-list");

  function projectSay(text) {
    if (projectStatus) {
      projectStatus.textContent = text;
    }
  }

  function clearProjectForm() {
    editingProject = "";
    projectForm.reset();
    document.getElementById("project-submit").textContent = "Publish";
  }

  function loadProjects() {
    if (!projectPanel) {
      return Promise.resolve();
    }
    projectPanel.hidden = false;
    return fetch("/api/projects", { headers: { accept: "application/json" } }).then(function (response) {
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
    projectList.replaceChildren();
    projects.forEach(function (item) {
      if (!item || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(item.slug || "")) {
        return;
      }
      var row = document.createElement("li");
      var title = document.createElement("span");
      title.textContent = item.title || item.slug;
      var actions = document.createElement("span");
      var edit = document.createElement("button");
      edit.type = "button";
      edit.className = "btn quiet";
      edit.textContent = "Edit";
      edit.addEventListener("click", function () {
        startProjectEdit(item.slug);
      });
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "btn quiet";
      remove.textContent = "Remove";
      remove.addEventListener("click", function () {
        removeProject(item.slug);
      });
      actions.appendChild(edit);
      actions.appendChild(remove);
      row.appendChild(title);
      row.appendChild(actions);
      projectList.appendChild(row);
    });
  }

  function startProjectEdit(slug) {
    fetch("/api/projects/" + slug, { headers: { accept: "application/json" } }).then(function (response) {
      if (!response.ok) {
        throw new Error("project");
      }
      return response.json();
    }).then(function (payload) {
      var item = payload.project;
      if (!item) {
        projectSay("That project was not found.");
        return;
      }
      editingProject = slug;
      document.getElementById("project-title").value = item.title || "";
      document.getElementById("project-body").value = item.body || "";
      document.getElementById("project-submit").textContent = "Save";
      projectSay("Saving keeps the same address. Choose pictures only if you want to replace them.");
    }).catch(function () {
      projectSay("That project could not be opened.");
    });
  }

  function removeProject(slug) {
    var headers = { "content-type": "application/json", accept: "application/json" };
    if (currentToken) {
      headers.authorization = "Bearer " + currentToken;
    }
    fetch("/api/projects/delete", {
      method: "POST",
      headers: headers,
      body: JSON.stringify({ slug: slug }),
    }).then(function (response) {
      if (response.status === 401) {
        showSignedOut("Sign in to add a project.");
        return null;
      }
      if (!response.ok) {
        throw new Error("delete");
      }
      if (editingProject === slug) {
        clearProjectForm();
      }
      projectSay("Removed.");
      return loadProjects();
    }).catch(function () {
      projectSay("That project could not be removed.");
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
      fetch("/api/uploads", {
        method: "POST",
        headers: headers,
        body: JSON.stringify({ purpose: purpose, content_type: file.type })
      }).then(function (response) {
        return response.json().then(function (ticket) {
          if (!response.ok || !ticket || !ticket.key) {
            reject(new Error("picture"));
            return null;
          }
          if (ticket.upload_url) {
            var form = new FormData();
            var fields = ticket.fields || {};
            Object.keys(fields).forEach(function (name) {
              form.append(name, fields[name]);
            });
            form.append("file", file);
            return fetch(ticket.upload_url, { method: "POST", body: form }).then(function (uploaded) {
              if (!uploaded.ok) {
                reject(new Error("picture"));
                return null;
              }
              resolve(ticket.key);
              return null;
            });
          }
          return fetch(ticket.upload_path, {
            method: "PUT",
            headers: { "content-type": file.type },
            body: file
          }).then(function (uploaded) {
            if (!uploaded.ok) {
              reject(new Error("picture"));
              return null;
            }
            resolve(ticket.key);
            return null;
          });
        });
      }).catch(function () {
        reject(new Error("picture"));
      });
    });
  }

  function picturesPayload(files) {
    var pending = [];
    for (var index = 0; index < files.length; index += 1) {
      pending.push(storePicture(files[index], "project"));
    }
    return Promise.all(pending);
  }

  if (projectForm) {
    document.getElementById("project-clear").addEventListener("click", function () {
      clearProjectForm();
      projectSay("");
    });
    projectForm.addEventListener("submit", function (event) {
      event.preventDefault();
      var button = document.getElementById("project-submit");
      button.disabled = true;
      var files = document.getElementById("project-images").files;
      picturesPayload(files).then(function (images) {
        var keys = images.filter(Boolean);
        var payload = {
          title: document.getElementById("project-title").value,
          body: document.getElementById("project-body").value,
        };
        var url = "/api/projects";
        if (editingProject) {
          payload.slug = editingProject;
          url = "/api/projects/update";
          if (keys.length) {
            payload.image_keys = keys;
          }
        } else if (keys.length) {
          payload.image_keys = keys;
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
          projectSay(editingProject ? "Saved." : "Published.");
          clearProjectForm();
          return loadProjects();
        });
      }).catch(function () {
        button.disabled = false;
        projectSay("That project could not be saved.");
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
    document.getElementById("post-remove").addEventListener("click", function () {
      if (editingSlug) {
        removePost(editingSlug);
      }
    });
    document.getElementById("post-images").addEventListener("change", function (event) {
      addDraftFiles(event.target.files || []);
      event.target.value = "";
    });
    postForm.addEventListener("submit", function (event) {
      event.preventDefault();
      var button = document.getElementById("post-submit");
      button.disabled = true;
      var chosen = orderedPictures();
      Promise.all(chosen.map(function (picture) {
        if (picture.file) {
          return storePicture(picture.file, "post");
        }
        return Promise.resolve(picture.key);
      })).then(function (keys) {
        var payload = {
          title: document.getElementById("post-title").value,
          body: document.getElementById("post-body").value,
          image_keys: keys.filter(Boolean),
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
      }).catch(function () {
        button.disabled = false;
        postSay("That article could not be saved.");
      });
    });
  }

  function showSignedOut(message) {
    signOut.hidden = true;
    signIn.hidden = false;
    forgotPassword.hidden = false;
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
    if (postPanel && !document.getElementById("enquiry-rows")) {
      sessionStorage.setItem("codified_admin_return", "articles");
    } else {
      sessionStorage.removeItem("codified_admin_return");
    }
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
      if (sessionStorage.getItem("codified_admin_return") === "articles") {
        sessionStorage.removeItem("codified_admin_return");
        location.assign("/admin-articles.html");
        return null;
      }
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

  function openPage(token) {
    if (document.getElementById("enquiry-rows")) {
      return loadList(token);
    }
    currentToken = token || "";
    if (postPanel) {
      return loadPosts();
    }
    return Promise.resolve();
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
