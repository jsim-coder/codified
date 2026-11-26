(function () {
  var statusNode = document.getElementById("project-status");
  var listNode = document.getElementById("project-list");
  var projectNode = document.getElementById("project");

  function say(text) {
    if (statusNode) {
      statusNode.textContent = text;
    }
  }

  function safeSlug(value) {
    return /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(value) ? value : "";
  }

  function safeImage(value) {
    if (typeof value !== "string" || value.indexOf("..") !== -1) {
      return "";
    }
    var rest = value.indexOf("/media/projects/") === 0 ? value.slice("/media/projects/".length) : "";
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*\/\d{2}\.(jpg|png|webp)$/.test(rest)) {
      return "";
    }
    return value;
  }

  function slugFromPath() {
    var path = location.pathname;
    var at = path.indexOf("/projects/");
    if (at === -1) {
      return "";
    }
    var rest = decodeURIComponent(path.slice(at + "/projects/".length)).replace(/\.html$/, "");
    if (rest.indexOf("/") !== -1) {
      return "";
    }
    return safeSlug(rest);
  }

  function addInlines(parent, runs) {
    (runs || []).forEach(function (run) {
      if (!run || typeof run.text !== "string" || !run.text) {
        return;
      }
      var node = run.bold === true ? document.createElement("strong") : document.createElement("span");
      node.textContent = run.text;
      parent.appendChild(node);
    });
  }

  function addBlocks(parent, blocks) {
    (blocks || []).forEach(function (block) {
      if (!block || typeof block.type !== "string") {
        return;
      }
      if (block.type === "p" || block.type === "h2" || block.type === "h3") {
        var text = document.createElement(block.type);
        addInlines(text, block.inlines);
        parent.appendChild(text);
        return;
      }
      if (block.type === "hr") {
        parent.appendChild(document.createElement("hr"));
        return;
      }
      if (block.type === "ul" || block.type === "ol") {
        var list = document.createElement(block.type);
        (block.items || []).forEach(function (item) {
          var line = document.createElement("li");
          addInlines(line, item);
          list.appendChild(line);
        });
        parent.appendChild(list);
        return;
      }
      if (block.type === "table") {
        parent.appendChild(buildTable(block));
      }
    });
  }

  function buildTable(block) {
    var wrap = document.createElement("div");
    wrap.className = "table-wrap";
    var table = document.createElement("table");
    var head = document.createElement("thead");
    var headRow = document.createElement("tr");
    (block.header || []).forEach(function (cell, index) {
      headRow.appendChild(buildCell("th", cell, (block.align || [])[index]));
    });
    head.appendChild(headRow);
    table.appendChild(head);
    var body = document.createElement("tbody");
    (block.rows || []).forEach(function (row) {
      var line = document.createElement("tr");
      row.forEach(function (cell, index) {
        line.appendChild(buildCell("td", cell, (block.align || [])[index]));
      });
      body.appendChild(line);
    });
    table.appendChild(body);
    wrap.appendChild(table);
    return wrap;
  }

  function buildCell(tag, runs, align) {
    var cell = document.createElement(tag);
    if (align === "right" || align === "center") {
      cell.className = align;
    }
    addInlines(cell, runs);
    return cell;
  }

  function renderList(projects) {
    listNode.replaceChildren();
    if (!projects.length) {
      say("Nothing is published yet.");
      return;
    }
    say("");
    projects.forEach(function (item) {
      var slug = safeSlug(item.slug);
      if (!slug) {
        return;
      }
      var link = document.createElement("a");
      var image = safeImage(item.image);
      link.className = image ? "article-row has-figure" : "article-row";
      link.href = "/projects/" + slug;
      if (image) {
        var picture = document.createElement("img");
        picture.className = "article-thumb";
        picture.alt = "";
        picture.src = image;
        link.appendChild(picture);
      }
      var copy = document.createElement("div");
      var title = document.createElement("h2");
      title.textContent = item.title || "";
      var preview = document.createElement("p");
      preview.textContent = item.standfirst || "";
      copy.appendChild(title);
      copy.appendChild(preview);
      link.appendChild(copy);
      listNode.appendChild(link);
    });
  }

  function renderProject(item) {
    projectNode.replaceChildren();
    if (!item) {
      say("That project is not published.");
      return;
    }
    say("");
    document.title = (item.title || "Project") + " — Codified";
    var kicker = document.createElement("p");
    kicker.className = "index";
    kicker.textContent = "Project";
    var title = document.createElement("h1");
    title.textContent = item.title || "";
    projectNode.appendChild(kicker);
    projectNode.appendChild(title);
    var body = document.createElement("div");
    body.className = "project-body";
    addBlocks(body, item.blocks);
    projectNode.appendChild(body);
    var snaps = document.createElement("div");
    snaps.className = "project-shots";
    (item.images || []).forEach(function (src) {
      var image = safeImage(src);
      if (!image) {
        return;
      }
      var picture = document.createElement("img");
      picture.className = "project-shot";
      picture.alt = "";
      picture.src = image;
      snaps.appendChild(picture);
    });
    if (snaps.childNodes.length) {
      projectNode.appendChild(snaps);
    }
    var back = document.createElement("a");
    back.className = "btn";
    back.href = "/projects.html";
    back.textContent = "All projects";
    projectNode.appendChild(back);
  }

  function load(url) {
    return fetch(url, { headers: { accept: "application/json" } }).then(function (response) {
      if (!response.ok) {
        throw new Error("load");
      }
      return response.json();
    });
  }

  var slug = slugFromPath();
  if (projectNode && slug) {
    load("/api/projects/" + slug).then(function (payload) {
      renderProject(payload.project || null);
    }).catch(function () {
      say("That project could not be loaded.");
    });
    return;
  }
  if (listNode) {
    load("/api/projects").then(function (payload) {
      renderList(payload.projects || []);
    }).catch(function () {
      say("The projects could not be loaded.");
    });
  }
})();
