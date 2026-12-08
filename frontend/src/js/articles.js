(function () {
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  var statusNode = document.getElementById("article-status");
  var listNode = document.getElementById("article-list");
  var articleNode = document.getElementById("article");

  function say(text) {
    if (statusNode) {
      statusNode.textContent = text;
    }
  }

  function shownDate(iso) {
    var parts = String(iso || "").slice(0, 10).split("-");
    if (parts.length !== 3) {
      return "";
    }
    return Number(parts[2]) + " " + MONTHS[Number(parts[1]) - 1] + " " + parts[0];
  }

  function safeSlug(value) {
    return /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(value) ? value : "";
  }

  function safeImage(value) {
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

  function articleImages(item) {
    var raw = item && Array.isArray(item.images) && item.images.length ? item.images : [item && item.image];
    var images = [];
    raw.forEach(function (value) {
      var image = safeImage(value);
      if (image && images.indexOf(image) === -1) {
        images.push(image);
      }
    });
    return images;
  }

  function figure(src, className) {
    var picture = document.createElement("img");
    picture.className = className;
    picture.alt = "";
    picture.src = src;
    return picture;
  }

  function slugFromPath() {
    var path = location.pathname;
    var at = path.indexOf("/articles/");
    if (at === -1) {
      return "";
    }
    var rest = decodeURIComponent(path.slice(at + "/articles/".length)).replace(/\.html$/, "");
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
    var head = document.createElement("tr");
    (block.header || []).forEach(function (cell, index) {
      head.appendChild(buildCell("th", cell, (block.align || [])[index]));
    });
    var thead = document.createElement("thead");
    thead.appendChild(head);
    table.appendChild(thead);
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

  function renderList(articles) {
    listNode.replaceChildren();
    if (!articles.length) {
      say("Nothing is published yet.");
      return;
    }
    say("");
    articles.forEach(function (item) {
      var slug = safeSlug(item.slug);
      if (!slug) {
        return;
      }
      var link = document.createElement("a");
      link.className = item.image ? "article-row has-figure" : "article-row";
      link.href = "/articles/" + slug;
      var image = safeImage(item.image);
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
      var time = document.createElement("time");
      time.dateTime = String(item.created_at || "").slice(0, 10);
      time.textContent = shownDate(item.created_at);
      var preview = document.createElement("p");
      preview.textContent = item.standfirst || "";
      copy.appendChild(title);
      copy.appendChild(time);
      copy.appendChild(preview);
      link.appendChild(copy);
      listNode.appendChild(link);
    });
  }

  function renderArticle(item) {
    articleNode.replaceChildren();
    if (!item) {
      say("That article is not published.");
      return;
    }
    say("");
    document.title = (item.title || "Article") + " — Codified";
    var kicker = document.createElement("p");
    kicker.className = "index";
    kicker.textContent = "Article";
    var title = document.createElement("h1");
    title.textContent = item.title || "";
    var time = document.createElement("time");
    time.className = "article-date";
    time.dateTime = String(item.created_at || "").slice(0, 10);
    time.textContent = shownDate(item.created_at);
    articleNode.appendChild(kicker);
    articleNode.appendChild(title);
    articleNode.appendChild(time);
    var images = articleImages(item);
    var heading = safeImage(item.heading);
    var below = images;
    if (heading) {
      articleNode.appendChild(figure(heading, "article-figure"));
      below = images.filter(function (src) {
        return src !== heading;
      });
    } else if (item.heading !== "") {
      if (images.length) {
        articleNode.appendChild(figure(images[0], "article-figure"));
        below = images.slice(1);
      }
    }
    var body = document.createElement("div");
    body.className = "article-body";
    addBlocks(body, item.blocks);
    articleNode.appendChild(body);
    if (below.length) {
      var more = document.createElement("div");
      more.className = "article-more";
      below.forEach(function (src) {
        more.appendChild(figure(src, "article-figure"));
      });
      articleNode.appendChild(more);
    }
    var back = document.createElement("a");
    back.className = "btn";
    back.href = "/articles.html";
    back.textContent = "All articles";
    articleNode.appendChild(back);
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
  if (articleNode && slug) {
    load("/api/posts/" + slug).then(function (payload) {
      renderArticle(payload.article || null);
    }).catch(function () {
      say("That article could not be loaded.");
    });
    return;
  }
  if (listNode) {
    load("/api/posts").then(function (payload) {
      renderList(payload.articles || []);
    }).catch(function () {
      say("The articles could not be loaded.");
    });
  }
})();
