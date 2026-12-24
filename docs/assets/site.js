/*
 * PQ-TLS documentation site behavior. No network requests, no storage.
 *
 * 1. Language picker (partials/languages.html): closes with Escape or an
 *    outside click. It is a native <details>, so it works without this file.
 * 2. Quick help: a small, rule-based guide. It matches the reader's words to
 *    curated answers taken from these docs and links to the source page. It
 *    is not an AI model. Unmatched questions go to the site search.
 *
 * Every answer must stay traceable to a current guide. Link targets are
 * checked at build time by docs/mkdocs/hooks.py (paths passed to link()).
 */
(function () {
  "use strict";

  // ---------- Paths ----------

  function siteRoot() {
    var base = ".";
    var node = document.getElementById("__config");
    if (node) {
      try {
        base = JSON.parse(node.textContent).base || ".";
      } catch (error) {
        base = ".";
      }
    }
    return new URL(base.replace(/\/?$/, "/"), window.location.href);
  }

  var ROOT = siteRoot();

  function link(path, text) {
    return { href: new URL(path, ROOT).href, text: text };
  }

  function currentPath() {
    var here = window.location.href.split("#")[0].split("?")[0];
    return here.indexOf(ROOT.href) === 0 ? here.slice(ROOT.href.length) : "";
  }

  // ---------- Curated answers ----------

  var ANSWERS = [
    {
      id: "start",
      question: "How do I get started?",
      keywords: ["start", "started", "begin", "install", "first", "try", "quickstart", "setup", "set up", "get started"],
      answer: [
        "Start with the first run. It needs Python 3.10 or later and a clone of this repository, and it scans a bundled example service offline: no cloud account, running application or deployment."
      ],
      links: [link("docs/first-run.html", "First run guide"), link("index.html#try-it-on-the-example-service", "Example scan on the home page")]
    },
    {
      id: "what",
      question: "What is PQ-TLS?",
      keywords: ["what is pq-tls", "what is pqtls", "what is this", "about", "purpose", "why", "overview", "toolkit", "what is it for"],
      answer: [
        "PQ-TLS helps a team verify a migration to hybrid TLS. It answers three questions: which connections your code depends on, what key exchange your deployed endpoint negotiated, and what the clients reaching NGINX actually used."
      ],
      links: [link("overview.html", "Overview"), link("docs/philosophy.html", "Project philosophy")]
    },
    {
      id: "new",
      question: "What is new in 0.11.0?",
      keywords: ["what is new", "what s new", "whats new", "new in", "new feature", "new features", "news", "latest", "changelog", "release notes", "what changed", "upgrade", "upgrading", "0 11 0", "0 11 1", "0 11"],
      answer: [
        "Version 0.11.0 can check servers that ask for a client certificate, compare two handshakes with the same server, and follow a classical result with a handshake that offers only the hybrid group. Collector 0.9.0 counts requests on fresh and on resumed TLS sessions apart, the recorded SSH check labels key exchange names, and the pqtls-audit skill guides a readiness audit. Version 0.11.1 has the same code and adds package details for PyPI.",
        "The new features are tested on loopback. Some results change for existing checks, so read that section before you upgrade."
      ],
      links: [link("index.html#whats-new", "New in 0.11.0"), link("pytest-pqtls/index.html#what-changes-for-existing-checks", "What changes for existing checks"), link("verification/0.11.0.html", "0.11.0 release checks"), link("CHANGELOG.html", "Changelog")]
    },
    {
      id: "hybrid",
      question: "What is hybrid key exchange?",
      keywords: ["hybrid", "post-quantum", "post quantum", "pqc", "quantum", "x25519mlkem768", "mlkem", "ml-kem", "kyber", "key exchange"],
      answer: [
        "Hybrid key exchange combines a classical algorithm with a post-quantum one in the same TLS handshake. PQ-TLS checks for X25519MLKEM768, which pairs X25519 with ML-KEM-768."
      ],
      links: [link("editions/en/paper/hybrid-tls-field-guide.html", "Field guide"), link("docs/architecture.html", "Architecture and data flow")]
    },
    {
      id: "proves",
      question: "What does a hybrid result prove?",
      keywords: ["prove", "proves", "proof", "hybrid result", "scope", "guarantee", "enough", "rely", "trust", "evidence", "result", "results", "pass", "passed", "passing", "probe", "actually", "clients use", "really"],
      answer: [
        "A hybrid probe result means a certificate-verified TLS 1.3 handshake with the configured origin selected X25519MLKEM768 from the probe's offer.",
        "It does not yet cover your actual application client, every address behind a load balancer or other TLS legs."
      ],
      links: [link("LIMITATIONS.html", "What each result proves")]
    },
    {
      id: "sample",
      question: "Is the example report a live measurement?",
      keywords: ["sample", "example report", "live", "real", "measurement", "packaged", "archived", "loopback", "report", "pdf"],
      answer: [
        "No. The example report and its figures come from an archived loopback run packaged with the release. For a current result, run the tools yourself."
      ],
      links: [link("local-example/report/report.html", "Example report (HTML)"), link("docs/first-run.html", "First run guide")]
    },
    {
      id: "languages",
      question: "Which languages are available?",
      keywords: ["language", "languages", "translation", "translated", "translate", "arabic", "german", "spanish", "french", "hindi", "japanese", "korean", "dutch", "persian", "farsi", "portuguese", "russian", "turkish", "ukrainian", "chinese", "english", "edition", "editions"],
      answer: [
        "The field guide is available in 15 languages, each with a PDF. These editions capture the 0.8.0 guidance; the current documentation is in English.",
        "Use the Languages button at the top of any page to switch."
      ],
      links: [link("editions/index.html", "All editions")]
    },
    {
      id: "windows",
      question: "Does it work on Windows?",
      keywords: ["windows", "powershell", "wsl", "linux", "mac", "macos", "platform", "operating system"],
      answer: [
        "Windows verification covers the offline scan. The hybrid TLS client demo runs on Linux or WSL2 with a group-aware Python 3.15 and OpenSSL 3.5. The collector builds from source with Rust and was tested on Linux x86-64."
      ],
      links: [link("docs/first-run.html", "First run guide"), link("LIMITATIONS.html", "Limitations")]
    },
    {
      id: "deploy",
      question: "How do I check my deployment?",
      keywords: ["deployment", "deploy", "production", "endpoint", "server", "check my", "hostname", "origin", "scan-check", "config", "staging"],
      answer: [
        "Copy the example deployment configuration, replace its origins with hostnames you operate, and run pqtls-scan-check with --config.",
        "In the JSON, read endpoint_checks for measured results and unresolved_findings for anything left unmapped."
      ],
      links: [link("docs/first-run.html#check-a-deployment-you-operate", "Check a deployment you operate"), link("pytest-pqtls/discovery/index.html", "Discovery guide")]
    },
    {
      id: "words",
      question: "What do Hybrid, Classical, Inconclusive and Refused mean?",
      keywords: ["classical", "inconclusive", "verdict", "status", "outcome", "mean", "means", "meaning", "definition"],
      answer: [
        "Hybrid: the probe negotiated the target hybrid key-exchange group. Classical: it negotiated a recognized classical group. Inconclusive: the check could not establish either outcome. Refused: the TLS handshake completed and the server then refused the client's certificate; the group is still what was negotiated. Read the reason and group fields for details."
      ],
      links: [link("ACCESSIBILITY.html#read-results-without-a-dashboard", "Read results without a dashboard")]
    },
    {
      id: "mtls",
      question: "Does it work with mutual TLS?",
      keywords: ["mutual tls", "mtls", "mutual", "client certificate", "client certificates", "client cert", "client authentication", "client auth", "ssl_verify_client", "refused"],
      answer: [
        "Yes, the group check works on endpoints that ask for a client certificate, because TLS 1.3 settles the key exchange before the server checks the client. The probe can present a client certificate, and it reports a refusal that the server signals in the handshake as refused, together with the negotiated group.",
        "A refusal at the HTTP level, as NGINX does it, is not visible to the probe."
      ],
      links: [link("pytest-pqtls/index.html#check-an-endpoint-that-asks-for-a-client-certificate", "Client certificates in the probe guide"), link("pytest-pqtls/nginx/index.html#require-client-certificates-with-nginx", "Measured NGINX behavior")]
    },
    {
      id: "motion",
      question: "Can I turn off the animation?",
      keywords: ["animation", "motion", "progress", "color", "colour", "no-progress", "no_color", "accessibility", "accessible", "screen reader"],
      answer: [
        "Yes. Add --no-progress to pqtls-scan or pqtls-scan-check for a still display. Set NO_COLOR=1 to remove color. The JSON results stay the same."
      ],
      links: [link("ACCESSIBILITY.html", "Accessibility guide")]
    },
    {
      id: "tested",
      question: "How is it tested?",
      keywords: ["tested", "test", "tests", "verified", "verification", "ci", "coverage", "passes", "quality", "release", "how many tests", "pull request"],
      answer: [
        "The installed 0.11.0 wheel passed 1,929 tests in WSL on Python 3.15.1, with six skips for opt-in vectors, and its mutual TLS, policy and drift checks passed against a real NGINX. Windows verification covers offline scans. The 0.11.1 wheel holds the same Python modules, byte for byte. Live cloud checks are deferred.",
        "The source of 0.11.0 has 1,935 tests, counted on 2026-12-16. Every pull request runs them on Python 3.10 to 3.15. On the 0.10.1 source, measured on 2026-12-10, they executed 87.9% of the toolkit's lines on Python 3.15.1."
      ],
      links: [link("verification/0.11.1.html", "0.11.1 release checks"), link("verification/0.11.0.html", "0.11.0 release checks"), link("LIMITATIONS.html#validation-status", "Validation status"), link("pytest-pqtls/TESTING.html#what-the-suite-contains", "What the suite contains")]
    },
    {
      id: "python",
      question: "Which Python versions does it support?",
      keywords: ["python", "python version", "python versions", "which python", "interpreter", "openssl", "runtime"],
      answer: [
        "PQ-TLS installs on Python 3.10 or later, and every pull request runs the test suite on Python 3.10 to 3.15.",
        "Measuring a negotiated group needs Python 3.15+ linked to hybrid-capable OpenSSL 3.5+. With an older application interpreter, the pytest fixture can start its TLS helper on a separate Python 3.15."
      ],
      links: [link("pytest-pqtls/TESTING.html#runtimes-without-hybrid-tls-support", "Runtimes without hybrid TLS support"), link("pytest-pqtls/TESTING.html#continuous-integration", "Continuous integration")]
    },
    {
      id: "report",
      question: "How do I report a problem?",
      keywords: ["report", "bug", "issue", "problem", "barrier", "feedback", "contact", "broken"],
      answer: [
        "Describe the command or page, the PQ-TLS version, what you tried, what you expected and what happened. A text description is enough."
      ],
      links: [link("ACCESSIBILITY.html#report-an-accessibility-barrier", "Report a barrier"), link("CONTRIBUTING.html", "Contribution guide")]
    },
    {
      id: "code",
      question: "Where is the code for a component?",
      keywords: ["code", "source", "where", "repository", "folder", "directory", "map", "contribute", "change", "implementation"],
      answer: [
        "The repository map lists where each component's implementation, tests and guide live."
      ],
      links: [link("docs/repository.html", "Repository map"), link("CONTRIBUTING.html", "Contribution guide")]
    },
    {
      id: "credit",
      question: "Who made PQ-TLS?",
      keywords: ["who", "author", "authors", "maintainer", "maintains", "maintained", "created", "creator", "made", "owner", "wrote", "cite", "citation", "credit"],
      answer: [
        "PQ-TLS is created and maintained by Hirad Emamialagha. It is MIT-licensed."
      ],
      links: [link("overview.html#author", "Author"), link("CONTRIBUTING.html", "Contribution guide")]
    }
  ];

  var SUGGESTED = ["new", "start", "proves", "sample", "tested", "languages", "windows"];

  var PAGE_TIPS = [
    { prefix: "editions/", text: "This is an archived 0.8.0 edition. For current commands, use the English documentation." },
    { prefix: "docs/milestones/", text: "Evidence pages record what was checked, where and when. Check the date and scope before relying on a result." },
    { prefix: "verification/", text: "Evidence pages record what was checked, where and when. Check the date and scope before relying on a result." },
    { prefix: "local-example/", text: "These files come from an archived loopback run, not a live measurement." },
    { prefix: "docs/first-run", text: "Prefer a still display? Add --no-progress to the scan command." }
  ];

  // ---------- Matching ----------

  function normalize(text) {
    return " " + text.toLowerCase().replace(/[^a-z0-9À-￿+\-_ ]+/g, " ").replace(/\s+/g, " ").trim() + " ";
  }

  function findAnswer(query) {
    var text = normalize(query);
    var best = null;
    var bestScore = 0;
    ANSWERS.forEach(function (entry) {
      var score = 0;
      entry.keywords.forEach(function (keyword) {
        if (text.indexOf(" " + keyword + " ") !== -1) {
          score += keyword.indexOf(" ") !== -1 ? 3 : 2;
        } else if (keyword.length > 4 && text.indexOf(keyword) !== -1) {
          score += 1;
        }
      });
      if (score > bestScore) {
        best = entry;
        bestScore = score;
      }
    });
    return bestScore >= 2 ? best : null;
  }

  // ---------- Small DOM helpers ----------

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) {
      if (key === "text") {
        node.textContent = attrs[key];
      } else {
        node.setAttribute(key, attrs[key]);
      }
    });
    (children || []).forEach(function (child) {
      node.appendChild(child);
    });
    return node;
  }

  function icon(path) {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    var shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
    shape.setAttribute("d", path);
    svg.appendChild(shape);
    return svg;
  }

  var ICON_HELP = "M11 18h2v-2h-2v2Zm1-16a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm0 18a8 8 0 1 1 0-16 8 8 0 0 1 0 16Zm0-14a4 4 0 0 0-4 4h2a2 2 0 1 1 4 0c0 2-3 1.75-3 5h2c0-2.25 3-2.5 3-5a4 4 0 0 0-4-4Z";
  var ICON_CLOSE = "M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12 19 6.41Z";

  // ---------- Language picker ----------

  function initLanguagePicker() {
    var picker = document.querySelector("[data-pq-lang]");
    if (!picker) {
      return;
    }
    var summary = picker.querySelector("summary");
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && picker.open) {
        picker.open = false;
        summary.focus();
      }
    });
    document.addEventListener("click", function (event) {
      if (picker.open && !picker.contains(event.target)) {
        picker.open = false;
      }
    });
    picker.addEventListener("focusout", function (event) {
      if (picker.open && event.relatedTarget && !picker.contains(event.relatedTarget)) {
        picker.open = false;
      }
    });
  }

  // ---------- Quick help ----------

  function initHelp() {
    var toggle = el("button", {
      type: "button",
      class: "pq-help-toggle",
      "aria-expanded": "false",
      "aria-controls": "pq-help"
    }, [icon(ICON_HELP), el("span", { class: "pq-help-toggle__label", text: "Quick help" })]);

    var log = el("div", { class: "pq-help__log", role: "log", "aria-live": "polite", "aria-label": "Conversation" });
    var chips = el("div", { class: "pq-help__chips", role: "group", "aria-label": "Suggested questions" });
    var input = el("input", {
      class: "pq-help__input",
      id: "pq-help-input",
      type: "text",
      autocomplete: "off",
      placeholder: "Type a question"
    });
    var form = el("form", { class: "pq-help__form" }, [
      el("label", { class: "pq-visually-hidden", for: "pq-help-input", text: "Your question" }),
      input,
      el("button", { class: "pq-help__send", type: "submit", text: "Ask" })
    ]);
    var close = el("button", { type: "button", class: "pq-help__close", "aria-label": "Close quick help" }, [icon(ICON_CLOSE)]);
    var panel = el("section", {
      id: "pq-help",
      class: "pq-help",
      role: "dialog",
      "aria-modal": "false",
      "aria-labelledby": "pq-help-title",
      "aria-describedby": "pq-help-subtitle",
      hidden: ""
    }, [
      el("div", { class: "pq-help__head" }, [
        el("div", {}, [
          el("h2", { class: "pq-help__title", id: "pq-help-title", text: "Quick help" }),
          el("p", {
            class: "pq-help__subtitle",
            id: "pq-help-subtitle",
            text: "Short answers from these docs, with links to the source. Not an AI model."
          })
        ]),
        close
      ]),
      log,
      chips,
      form
    ]);

    function say(paragraphs, links, who, tip) {
      var message = el("div", { class: "pq-help__msg pq-help__msg--" + who });
      if (tip) {
        message.appendChild(el("span", { class: "pq-help__tip", text: tip }));
      }
      paragraphs.forEach(function (text) {
        message.appendChild(el("p", { text: text }));
      });
      if (links && links.length) {
        var line = el("p");
        links.forEach(function (item, index) {
          if (index) {
            line.appendChild(document.createTextNode(" · "));
          }
          line.appendChild(el("a", { href: item.href, text: item.text }));
        });
        message.appendChild(line);
      }
      log.appendChild(message);
      log.scrollTop = log.scrollHeight;
    }

    function searchSite(query) {
      var searchToggle = document.getElementById("__search");
      var searchInput = document.querySelector("[data-md-component='search-query']");
      if (!searchToggle || !searchInput) {
        return false;
      }
      setOpen(false, false);
      searchToggle.checked = true;
      searchToggle.dispatchEvent(new Event("change"));
      searchInput.value = query;
      searchInput.focus();
      searchInput.dispatchEvent(new Event("input", { bubbles: true }));
      searchInput.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true }));
      return true;
    }

    function answer(query, entry) {
      say([query], null, "user");
      if (entry) {
        say(entry.answer, entry.links, "bot");
        return;
      }
      var message = el("div", { class: "pq-help__msg pq-help__msg--bot" }, [
        el("p", { text: "I don't have a short answer for that. The site search looks through every page." })
      ]);
      var button = el("button", { type: "button", class: "pq-help__chip", text: "Search the docs for “" + query + "”" });
      button.addEventListener("click", function () {
        searchSite(query);
      });
      message.appendChild(el("p", {}, [button]));
      log.appendChild(message);
      log.scrollTop = log.scrollHeight;
    }

    SUGGESTED.forEach(function (id) {
      var entry = ANSWERS.filter(function (item) { return item.id === id; })[0];
      var chip = el("button", { type: "button", class: "pq-help__chip", text: entry.question });
      chip.addEventListener("click", function () {
        answer(entry.question, entry);
      });
      chips.appendChild(chip);
    });

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var query = input.value.trim();
      if (!query) {
        return;
      }
      input.value = "";
      answer(query, findAnswer(query));
    });

    var greeted = false;

    function setOpen(open, restoreFocus) {
      panel.hidden = !open;
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {
        if (!greeted) {
          greeted = true;
          var path = currentPath();
          var tip = PAGE_TIPS.filter(function (item) { return path.indexOf(item.prefix) === 0; })[0];
          say(["Hi! Pick a question below or type your own. I'll point you to the page that answers it."], null, "bot",
            null);
          if (tip) {
            say([tip.text], null, "bot", "On this page");
          }
        }
        input.focus();
      } else if (restoreFocus) {
        toggle.focus();
      }
    }

    toggle.addEventListener("click", function () {
      setOpen(panel.hidden, true);
    });
    close.addEventListener("click", function () {
      setOpen(false, true);
    });
    panel.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        event.stopPropagation();
        setOpen(false, true);
      }
    });

    document.body.appendChild(panel);
    document.body.appendChild(toggle);
  }

  function init() {
    initLanguagePicker();
    initHelp();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
