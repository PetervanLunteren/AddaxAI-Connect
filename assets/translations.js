// The words and texts of the app in one language, next to the English, for
// people who speak it and want to check them. Fills <div id="translations">
// on the Languages page. The data comes from scripts/docs_translations.py.
(() => {
  const root = document.getElementById("translations");
  if (!root) return;

  const DATA = new URL("translations/", document.currentScript.src);
  // How many rows to show before "Show more". All of them at once is slow.
  const STEP = 100;

  const load = (name) =>
    fetch(new URL(`${name}.json`, DATA)).then((response) => {
      if (!response.ok) throw new Error(`${name}.json: ${response.status}`);
      return response.json();
    });

  // An element with its properties and children. Text goes in as text, never
  // as HTML.
  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };

  // A text as the app's files hold it has names and numbers in {{ }} and
  // marks for links in < >. Show the first as a grey word, leave out the
  // second.
  const readable = (text) =>
    text
      .replace(/<\/?[^>]+>/g, "")
      .split(/\{\{(.+?)\}\}/)
      .map((part, i) => (i % 2 ? el("span", { className: "tr-value" }, part) : part));

  // A small form on the clipboard, to fill in and paste in an email. The theme
  // does the rest: it copies data-clipboard-text and says "Copied". The {{ }}
  // stay in, so the place where the app fills in a value is not lost.
  const copyButton = (language, row) => {
    const form = [`Language: ${language}`, `English: ${row.english}`, `Now: ${row.translation}`, "Suggested: "];
    const button = el("button", { type: "button", className: "md-clipboard", title: "Copy to suggest a better one" });
    button.dataset.clipboardText = form.join("\n");
    return button;
  };

  // The language in the link (?language=es), so a link can be sent to someone
  // who speaks it. Else the reader's own when we have it, else the first one.
  const firstChoice = (codes) => {
    const linked = new URLSearchParams(location.search).get("language");
    const own = (linked ?? navigator.language).toLowerCase();
    return (
      codes.find((code) => own === code.toLowerCase()) ??
      codes.find((code) => own.split("-")[0] === code.toLowerCase().split("-")[0]) ??
      codes[0]
    );
  };

  const start = async () => {
    const languages = await load("languages");
    let data;
    let tab = "words";
    let limit = STEP;

    const language = el("select", { className: "tr-field", ariaLabel: "Language" });
    for (const [code, name] of Object.entries(languages)) language.append(el("option", { value: code }, name));
    language.value = firstChoice(Object.keys(languages));

    const tabs = Object.entries({ words: "Glossary", texts: "All texts" }).map(([value, label]) =>
      el("button", { type: "button", className: "tr-tab", value }, label),
    );
    const search = el("input", { type: "search", className: "tr-field tr-search", ariaLabel: "Search" });
    const count = el("p", { className: "tr-count", role: "status" });
    const result = el("div");
    const more = el("button", { type: "button", className: "md-button" }, "Show more");

    const find = () => {
      const query = search.value.trim().toLowerCase();
      if (!query) return data[tab];
      // Shortest first, so a search for a button shows the button and not a
      // long sentence that mentions it
      return data[tab]
        .filter((row) => `${row.english}\n${row.translation}`.toLowerCase().includes(query))
        .sort((a, b) => a.english.length - b.english.length);
    };

    const show = () => {
      const code = language.value;
      const name = languages[code];
      const rows = find();
      for (const button of tabs) button.ariaPressed = String(button.value === tab);
      search.placeholder = `Search in English or ${name}`;
      count.textContent = `${rows.length} ${rows.length === 1 ? "row" : "rows"}`;

      const body = rows.slice(0, limit).map((row) =>
        el(
          "tr",
          {},
          el("td", {}, ...readable(row.english), ...(row.meaning ? [el("div", { className: "tr-meaning" }, row.meaning)] : [])),
          el("td", { lang: code }, ...readable(row.translation)),
          el("td", {}, copyButton(name, row)),
        ),
      );
      const head = el("thead", {}, el("tr", {}, el("th", {}, "English"), el("th", {}, name), el("th", { className: "tr-copy" })));
      const table = el("table", { className: `tr-table tr-${tab}` }, head, el("tbody", {}, ...body));
      result.replaceChildren(table);
      if (rows.length > limit) result.append(more);
      if (tab === "words") {
        const style = data.style.flatMap((row) => [el("dt", {}, row.meaning), el("dd", { lang: code }, row.translation)]);
        result.append(el("details", {}, el("summary", {}, `How the app talks in ${name}`), el("dl", {}, ...style)));
      }
    };

    const showFromTop = () => {
      limit = STEP;
      show();
    };
    const loadLanguage = async () => {
      const code = language.value;
      const loaded = await load(code);
      // Another one can be picked while this one loads
      if (code !== language.value) return;
      data = loaded;
      showFromTop();
    };

    language.addEventListener("change", () => loadLanguage().catch(failed));
    search.addEventListener("input", showFromTop);
    for (const button of tabs) {
      button.addEventListener("click", () => {
        tab = button.value;
        showFromTop();
      });
    }
    more.addEventListener("click", () => {
      limit += STEP;
      show();
    });

    await loadLanguage();
    root.replaceChildren(
      el("div", { className: "tr-controls" }, language, el("div", { className: "tr-tabs", role: "group", ariaLabel: "What to show" }, ...tabs), search),
      count,
      result,
    );
  };

  const failed = (error) => {
    console.error(error);
    root.textContent = "The translations could not be loaded. Reload the page to try again.";
  };
  start().catch(failed);
})();
