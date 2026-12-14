/* ==========================================================================
   TrayBeat configuration page

   Part A: shared helpers (window.AppUtils)
   Part B: page logic (stations tree + general settings)

   The HTML file contains ALL markup. This script never builds HTML from strings:
   it fills text and values into existing elements, toggles `hidden` / classes,
   and clones the <template> elements for the station tree.
   ========================================================================== */


/* ==========================================================================
   Part A – shared helpers

   Exposed through one global object: window.AppUtils (reusable by other pages).

     $(selector, root)                find one element
     $$(selector, root)               find all elements (as an array)
     cloneTemplate(id)                copy the first element of a <template id="…">
     createStatus(element)            small helper for a status line
     initTabs(tabList, onChange)      make a row of tab buttons switch panels
     fetchJson(url, options)          fetch + JSON + readable errors
     setText(element, value)          set text with a fallback
     payloadToText(data)              string | Blob | ArrayBuffer -> string
   ========================================================================== */
(() => {
  "use strict";

  /** Shortcut for querySelector. */
  const $ = (selector, root = document) => root.querySelector(selector);

  /** Shortcut for querySelectorAll that returns a real array. */
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  /** Copy the first element inside <template id="id"> so it can be filled and inserted. */
  function cloneTemplate(id) {
    return document.getElementById(id).content.firstElementChild.cloneNode(true);
  }

  /**
   * Controls a status line such as <p class="status">.
   *   const status = createStatus($("#status"));
   *   status.set("Saved.", "success");   // kind: "", "error" or "success"
   */
  function createStatus(element) {
    return {
      set(message, kind = "") {
        element.textContent = message;
        element.className = ("status " + kind).trim();
      },
    };
  }

  /**
   * Make a tab bar work (click, arrow keys, Home/End).
   *
   * Markup: every tab is a <button role="tab" aria-controls="panel-id"> inside
   * the element `tabList`; every panel is an element with that id. The tab with
   * aria-selected="true" starts active. Panels of inactive tabs get `hidden`.
   *
   *   const tabs = initTabs($("#tabs"));
   *   tabs.select("tab-general");        // switch from code
   */
  function initTabs(tabList, onChange) {
    const tabs = $$('[role="tab"]', tabList);

    function select(tab, focus = false) {
      for (const other of tabs) {
        const active = other === tab;
        other.setAttribute("aria-selected", String(active));
        other.tabIndex = active ? 0 : -1;
        document.getElementById(other.getAttribute("aria-controls")).hidden = !active;
      }
      if (focus) tab.focus();
      if (onChange) onChange(tab.id);
    }

    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => select(tab));
      tab.addEventListener("keydown", event => {
        const last = tabs.length - 1;
        const target = {
          ArrowRight: tabs[index === last ? 0 : index + 1],
          ArrowLeft: tabs[index === 0 ? last : index - 1],
          Home: tabs[0], End: tabs[last]
        }[event.key];
        if (target) { event.preventDefault(); select(target, true); }
      });
    });

    select(tabs.find(tab => tab.getAttribute("aria-selected") === "true") || tabs[0]);
    return { select: id => select(tabs.find(tab => tab.id === id) || tabs[0]) };
  }

  /**
   * fetch() for JSON APIs. Returns the parsed body, or throws an Error whose
   * message is the server's "error" field (or the HTTP status).
   *
   *   const config = await fetchJson("/api/config");
   *   await fetchJson("/api/config", { method: "PUT", body: config });
   */
  async function fetchJson(url, { body, headers, ...options } = {}) {
    const init = { cache: "no-store", ...options, headers: { ...headers } };
    if (body !== undefined) {
      init.body = JSON.stringify(body);
      init.headers["Content-Type"] = "application/json";
    }
    const response = await fetch(url, init);
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
    return result;
  }

  /** Set an element's text; show `fallback` for null, undefined or "". */
  function setText(element, value, fallback = "—") {
    if (!element) return;
    element.textContent = value === null || value === undefined || value === ""
      ? fallback
      : String(value);
  }

  /** Turn a WebSocket payload into a string. */
  async function payloadToText(data) {
    if (typeof data === "string") return data;
    if (data instanceof Blob) return data.text();
    if (data instanceof ArrayBuffer) return new TextDecoder().decode(data);
    return String(data);
  }

  window.AppUtils = Object.freeze({
    $, $$, cloneTemplate, createStatus, initTabs, fetchJson, setText, payloadToText,
  });
})();


/* ==========================================================================
   Part B – configuration page logic

   Sections
     1. Configuration  constants and default values
     2. Page elements  references to the elements in the HTML, and the state
     3. Tree helpers   find / move items (no DOM)
     4. Validation     returns a list of errors (no DOM except reading the settings inputs)
     5. Tree view      fills the tree templates and handles drag & drop
     6. Station editor shows the fields that fit the selected item
     7. General tab    fills and reads the general settings inputs
     8. Actions        add, delete, change type
     9. Server         load and save
    10. Start

   The data is plain JSON:
     { config:   { tracelevel, http_port, … },      <- "General settings" tab
       stations: [ item, item, … ] }                <- "Stations" tab
   ========================================================================== */
(() => {
  "use strict";

  const { $, $$, cloneTemplate, createStatus, initTabs, fetchJson } = window.AppUtils;


  /* 1. Configuration ----------------------------------------------------- */

  const API_URL = "/api/config";
  const API_TEST_STATION = "/api/test_station";
  const API_PREVIEW_IMAGE = "/api/preview_image";

  const TYPES = ["webradio", "separator", "folder", "playlist"];

  /** Values a new item of each type starts with. */
  const DEFAULTS = {
    webradio: { caption: "", url: "", volumeDelta: 0 },
    playlist: { caption: "", path: "", volumeDelta: 0 },
    folder: { caption: "", items: [] },
    separator: {},
  };

  /** Symbol shown in front of an item in the tree. */
  const SYMBOLS = { folder: "▾", separator: "─" };
  const DEFAULT_SYMBOL = "•";

  /**
   * Default values of the general settings, used when the file does not contain
   * a setting yet. Every key needs an input with data-setting="key" in the HTML;
   * the input's own attributes (options, min, max, step) define what is valid.
   */
  const DEFAULT_GENERAL = {
    tracelevel: "DEBUG",
    http_port: 0,
    http_bind: "127.0.0.1",
    ws_port: 0,
    ws_bind: "127.0.0.1",
    icon_theme: "dark",
    mute_on_foreign_audio: ["fire*", "vlc*"],
    mute_delay_sec: 2.0,
    resume_delay_sec: 2.0,
    autoplay_on_start: true,
  };

  const SAVE_REMINDER = "Save the configuration to apply the changes.";

  /**
   * Make sure the loaded file has a "config" object: missing settings get their
   * defaults, unknown settings are kept untouched.
   */
  function normalizeConfig(loaded) {
    if (!isObject(loaded)) return loaded;
    const general = isObject(loaded.config) ? loaded.config : {};
    return { ...loaded, config: { ...structuredClone(DEFAULT_GENERAL), ...general } };
  }


  /* 2. Page elements and state ------------------------------------------- */

  const state = {
    config: normalizeConfig({ stations: [] }),
    selected: null,            // the item being edited (an object inside config)
    dragged: null,             // the item being dragged
    loaded: false,             // true after the first successful load
    errorsByPath: new Map(),   // "stations[0].items[2]" -> [messages]
  };

  const status = createStatus($("#status"));

  const tree = {
    container: $("#station-tree"),
    invalidMessage: $("#tree-invalid"),
    addItemButton: $("#add-item"),
  };

  const editor = {
    emptyView: $("#editor-empty"),
    form: $("#editor-form"),
    title: $("#editor-title"),
    typeSelect: $("#item-type"),
    fields: $$("#editor-form [data-field]"),      // inputs bound to item properties
    typedParts: $$("#editor-form [data-types]"),  // parts shown only for some types
    deleteButton: $("#delete-item"),
    testButton: $("#test-item"),
    image_previewButton: $("#image_preview-item"),
    imageInput: $("#item-image"),
    imagePreview:$("#image-dialog-preview")
  };

  const tabBadges = {
    stations: $("#tab-stations .badge-error"),
    general: $("#tab-general .badge-error"),
  };

  /** key -> { control, error }: the input and the message element of each general setting. */
  const general = {};
  for (const control of $$("[data-setting]")) {
    const key = control.dataset.setting;
    general[key] = { control, error: $(`[data-error-for="${key}"]`) };
  }


  /* 3. Tree helpers ------------------------------------------------------ */

  function isObject(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  /** Create a new item with the default values of its type. */
  function newItem(type = "webradio") {
    return { type, ...structuredClone(DEFAULTS[type]) };
  }

  /** Text shown in the tree for an item. */
  function displayName(item) {
    if (!isObject(item)) return "Invalid entry";
    if (item.type === "separator") return "Separator";
    const caption = typeof item.caption === "string" ? item.caption.trim() : "";
    return caption || `Untitled ${item.type ?? "entry"}`;
  }

  /** Find where an item lives: { list, index, parent } or null. */
  function findLocation(target, list = state.config?.stations, parent = null) {
    if (!Array.isArray(list)) return null;
    for (let index = 0; index < list.length; index += 1) {
      const item = list[index];
      if (item === target) return { list, index, parent };
      if (isObject(item) && item.type === "folder") {
        const found = findLocation(target, item.items, item);
        if (found) return found;
      }
    }
    return null;
  }

  /** True if `node` is `folder` itself or lies anywhere inside it. */
  function isInside(folder, node) {
    if (folder === node) return true;
    if (!isObject(folder) || folder.type !== "folder" || !Array.isArray(folder.items)) return false;
    return folder.items.some(child => isInside(child, node));
  }

  /** True if `list` is the items array of `folder` or of any folder inside it. */
  function containsList(folder, list) {
    if (!isObject(folder) || folder.type !== "folder" || !Array.isArray(folder.items)) return false;
    return folder.items === list || folder.items.some(child => containsList(child, list));
  }

  /**
   * Take `source` out of the tree and put it somewhere else.
   * `insert()` does the placing and returns false if it cannot; then nothing changes.
   */
  function relocate(source, insert) {
    const from = findLocation(source);
    if (!from) return false;

    from.list.splice(from.index, 1);
    if (!insert()) {
      from.list.splice(from.index, 0, source);   // put it back
      return false;
    }
    showSelection(source, `Item moved. ${SAVE_REMINDER}`);
    return true;
  }

  /** Move `source` before / after / inside `target`. */
  function moveItem(source, target, placement) {
    if (!isObject(source) || !isObject(target) || source === target) return false;
    if (placement === "inside" && target.type !== "folder") return false;
    if (isInside(source, target)) {
      status.set("An item cannot be moved into itself or one of its descendants.", "error");
      return false;
    }
    return relocate(source, () => {
      if (placement === "inside") {
        if (!Array.isArray(target.items)) target.items = [];
        target.items.push(source);
        return true;
      }
      const to = findLocation(target);
      if (!to) return false;
      to.list.splice(to.index + (placement === "after" ? 1 : 0), 0, source);
      return true;
    });
  }

  /** Move `source` to the end of a list (used when dropping on empty space). */
  function moveToListEnd(source, list) {
    if (!isObject(source) || !Array.isArray(list)) return false;
    if (containsList(source, list)) {
      status.set("An item cannot be moved into itself or one of its descendants.", "error");
      return false;
    }
    return relocate(source, () => { list.push(source); return true; });
  }


  /* 4. Validation -------------------------------------------------------- */

  /** True for "scheme:something" values such as http://… or file:///… */
  function isAbsoluteUri(value) {
    if (typeof value !== "string" || value.trim() === "") return false;
    try {
      new URL(value);
      return /^[A-Za-z][A-Za-z0-9+.-]*:/.test(value);
    } catch {
      return false;
    }
  }

  /** What kind of input is this? "select" | "checkbox" | "list" | "number" | "text" */
  function controlKind(control) {
    if (control.tagName === "SELECT") return "select";
    if (control.tagName === "TEXTAREA") return "list";
    return control.type === "checkbox" || control.type === "number" ? control.type : "text";
  }

  /**
   * Check one general setting against the attributes of its input in the HTML
   * (<option> list, min, max, step). Returns an error message, or null if fine.
   */
  function validateGeneralField(control, value) {
    switch (controlKind(control)) {
      case "select": {
        const options = [...control.options].map(option => option.value);
        return options.includes(value) ? null : `Must be one of ${options.join(", ")}.`;
      }
      case "checkbox":
        return typeof value === "boolean" ? null : "Must be on or off.";
      case "list":
        return Array.isArray(value) && value.every(name => typeof name === "string" && name.trim() !== "")
          ? null : "Must be a list of program names.";
      case "number": {
        if (typeof value !== "number" || !Number.isFinite(value)) return "Enter a number.";
        if (control.step === "1" && !Number.isInteger(value)) return "Enter a whole number.";
        if (control.min !== "" && value < Number(control.min)) return `Must be ${control.min} or more.`;
        if (control.max !== "" && value > Number(control.max)) return `Must be ${control.max} or less.`;
        return null;
      }
      default:   // text
        return typeof value === "string" && value.trim() !== "" ? null : "Must not be empty.";
    }
  }

  /**
   * Check the whole configuration.
   * Returns { errors: ["path: message"…], byPath: Map(path -> [message…]) }.
   * Paths look like "stations[0].items[1]" or "config.http_port".
   * Station fields that are missing are fine; fields that are present must be valid.
   */
  function validateConfig(config) {
    const errors = [];
    const byPath = new Map();

    function report(path, message) {
      errors.push(`${path}: ${message}`);
      byPath.set(path, [...(byPath.get(path) || []), message]);
    }

    /** Report an error if the field exists and is neither null nor a string. */
    function checkString(item, path, key) {
      if (Object.hasOwn(item, key) && item[key] !== null && typeof item[key] !== "string") {
        report(path, `${key} must be a string or null.`);
      }
    }

    function checkInteger(item, path, key, label) {
      if (Object.hasOwn(item, key) && !Number.isSafeInteger(item[key])) {
        report(path, `${label} must be an integer.`);
      }
    }

    function validateItem(item, path) {
      if (!isObject(item)) return report(path, "each station must be an object.");
      if (!TYPES.includes(item.type)) return report(path, `type must be one of ${TYPES.join(", ")}.`);

      checkString(item, path, "caption");

      if (item.type === "webradio") {
        checkString(item, path, "url");
        if (typeof item.url === "string" && !isAbsoluteUri(item.url)) {
          report(path, "url must be a valid absolute URI.");
        }
        checkString(item, path, "imageUrl");
        checkInteger(item, path, "volumeDelta", "volume gain");
      } else if (item.type === "playlist") {
        checkString(item, path, "path");
        checkInteger(item, path, "volumeDelta", "volume gain");
      } else if (item.type === "folder") {
        if (item.items !== undefined && item.items !== null && !Array.isArray(item.items)) {
          report(path, "items must be an array or null.");
        }
        if (Array.isArray(item.items)) {
          item.items.forEach((child, index) => validateItem(child, `${path}.items[${index}]`));
        }
      }
    }

    if (!isObject(config)) {
      errors.push("The configuration must be a JSON object.");
      return { errors, byPath };
    }

    // Station tree
    if (Array.isArray(config.stations)) {
      config.stations.forEach((item, index) => validateItem(item, `stations[${index}]`));
    } else {
      errors.push("stations must be an array.");
    }

    // General settings
    if (isObject(config.config)) {
      for (const [key, { control }] of Object.entries(general)) {
        const message = validateGeneralField(control, config.config[key]);
        if (message) report(`config.${key}`, message);
      }
    } else {
      report("config", "config must be an object.");
    }

    return { errors, byPath };
  }

  /**
   * Validate the whole configuration and update every error indicator
   * (tab badges and the messages under the general settings).
   * Returns the list of errors.
   */
  function revalidate() {
    const { errors, byPath } = validateConfig(state.config);
    state.errorsByPath = byPath;

    // Errors under "config…" belong to the General tab, all others to the Stations tab.
    let generalCount = 0;
    for (const [path, messages] of byPath) {
      if (path.startsWith("config")) generalCount += messages.length;
    }
    tabBadges.general.hidden = generalCount === 0;
    tabBadges.stations.hidden = errors.length - generalCount === 0;

    for (const [key, { control, error }] of Object.entries(general)) {
      const message = (byPath.get(`config.${key}`) || [])[0] || "";
      error.textContent = message;
      error.hidden = !message;
      control.setAttribute("aria-invalid", String(Boolean(message)));
    }
    return errors;
  }

  /** Show how many validation errors there are (called after every edit). */
  function reportValidation(errors) {
    if (errors.length) {
      status.set(`${errors.length} validation error(s) found. Check the red markers in the tree, the tabs and the settings.`, "error");
    } else {
      status.set("No validation errors. Changes have not been saved yet.");
    }
  }


  /* 5. Tree view --------------------------------------------------------- */

  const DROP_CLASSES = ["drop-before", "drop-after", "drop-inside"];

  /** Select an item (or nothing, for entries that are not editable objects) and redraw. */
  function showSelection(item, message) {
    state.selected = isObject(item) ? item : null;
    refreshTree();
    renderEditor();
    if (message) status.set(message);
  }

  /** Where in a row is the pointer? Middle of a folder = inside, else top/bottom half. */
  function getDropPlacement(item, event, row) {
    const rect = row.getBoundingClientRect();
    const ratio = (event.clientY - rect.top) / Math.max(rect.height, 1);
    if (item.type === "folder" && ratio >= 0.25 && ratio <= 0.75) return "inside";
    return ratio < 0.5 ? "before" : "after";
  }

  function clearDropIndicators() {
    $$("." + DROP_CLASSES.join(", .")).forEach(node => node.classList.remove(...DROP_CLASSES));
  }

  /** Finish a drop: run `move`, then reset drag state. */
  function finishDrop(move) {
    move(state.dragged);
    state.dragged = null;
    clearDropIndicators();
  }

  /** Make `target` accept drops of the dragged item and call `onDrop` when it happens. */
  function makeDropTarget(target, onDrop, { onEnter, onLeave } = {}) {
    target.addEventListener("dragover", event => {
      if (!state.dragged) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      onEnter?.(event);
    });
    target.addEventListener("dragleave", event => {
      if (!target.contains(event.relatedTarget)) onLeave?.();
    });
    target.addEventListener("drop", event => {
      if (!state.dragged) return;
      event.preventDefault();
      event.stopPropagation();
      onLeave?.();
      finishDrop(onDrop);
    });
  }

  /** Fill a copy of the tree-item template for one item and wire up its events. */
  function renderRow(item, path) {
    const listItem = cloneTemplate("tpl-tree-item");
    const row = $(".tree-row", listItem);
    const badge = $(".badge-error", listItem);

    const editable = isObject(item);
    const type = editable ? item.type : null;
    const errors = state.errorsByPath.get(path) || [];
    const isSelected = item === state.selected;

    // Fill in the data.
    $(".node-symbol", listItem).textContent = SYMBOLS[type] ?? DEFAULT_SYMBOL;
    $(".node-name", listItem).textContent = displayName(item);
    $(".node-type", listItem).textContent = TYPES.includes(type) ? type : "invalid";

    row.draggable = editable;
    row.classList.toggle("selected", isSelected);
    row.classList.toggle("invalid", errors.length > 0);
    row.setAttribute("aria-selected", String(isSelected));
    row.setAttribute("aria-label", errors.length
      ? `${displayName(item)}. Validation errors: ${errors.join("; ")}`
      : displayName(item));

    badge.hidden = errors.length === 0;
    badge.title = errors.join("\n");
    badge.setAttribute("aria-label", "Validation errors: " + errors.join("; "));

    // Select with mouse or keyboard.
    row.addEventListener("click", () => selectItem(item));
    row.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        selectItem(item);
      }
    });

    // Drag this row.
    row.addEventListener("dragstart", event => {
      if (!editable) return event.preventDefault();
      state.dragged = item;
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", "traybeat-station");
      row.classList.add("dragging");
    });
    row.addEventListener("dragend", () => {
      state.dragged = null;
      clearDropIndicators();
      refreshTree();
    });

    // Drop onto this row (before / after / inside).
    if (editable) {
      let placement = "after";
      row.addEventListener("dragover", event => {
        if (!state.dragged || state.dragged === item) return;
        placement = getDropPlacement(item, event, row);
        if (placement === "inside" && isInside(state.dragged, item)) return;
        event.preventDefault();
        event.stopPropagation();
        event.dataTransfer.dropEffect = "move";
        clearDropIndicators();
        row.classList.add("drop-" + placement);
      });
      row.addEventListener("dragleave", event => {
        if (!row.contains(event.relatedTarget)) row.classList.remove(...DROP_CLASSES);
      });
      row.addEventListener("drop", event => {
        if (!state.dragged || state.dragged === item) return;
        event.preventDefault();
        event.stopPropagation();
        finishDrop(dragged => moveItem(dragged, item, getDropPlacement(item, event, row)));
      });
    }
    return listItem;
  }

  /** Select an item when its row is clicked. */
  function selectItem(item) {
    showSelection(item);
    if (!isObject(item)) {
      status.set("This entry is not an object and cannot be edited. Its validation error is shown in the tree.", "error");
    }
  }

  /** Fill a copy of the list template with one entry per item (recursive for folders). */
  function renderList(items, path) {
    const list = cloneTemplate("tpl-tree-list");
    list.classList.toggle("tree-root", path === "stations");

    // Dropping on the list itself (not on a row) appends to the end of this list.
    list.addEventListener("dragover", event => {
      if (state.dragged && event.target === list) {
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
      }
    });
    list.addEventListener("drop", event => {
      if (!state.dragged || event.target !== list) return;
      event.preventDefault();
      event.stopPropagation();
      finishDrop(dragged => moveToListEnd(dragged, items));
    });

    if (!items.length) {
      const empty = cloneTemplate("tpl-tree-empty");
      makeDropTarget(empty, dragged => moveToListEnd(dragged, items), {
        onEnter: () => empty.classList.add("drag-over"),
        onLeave: () => empty.classList.remove("drag-over"),
      });
      list.append(empty);
    }

    items.forEach((item, index) => {
      const itemPath = `${path}[${index}]`;
      const listItem = renderRow(item, itemPath);
      if (isObject(item) && item.type === "folder") {
        listItem.append(renderList(Array.isArray(item.items) ? item.items : [], `${itemPath}.items`));
      }
      list.append(listItem);
    });
    return list;
  }

  /** Validate and redraw the tree. Returns the list of errors. */
  function refreshTree() {
    const errors = revalidate();
    const hasStations = isObject(state.config) && Array.isArray(state.config.stations);

    tree.addItemButton.disabled = !isObject(state.selected);
    tree.invalidMessage.hidden = hasStations;
    $(":scope > ul", tree.container)?.remove();
    if (hasStations) tree.container.append(renderList(state.config.stations, "stations"));
    return errors;
  }


  /* 6. Station editor ---------------------------------------------------- */

  /** Show the editor for the selected item: fill the inputs, show the fields of its type. */
  function renderEditor() {
    const item = state.selected;
    const hasItem = isObject(item);

    editor.emptyView.hidden = hasItem;
    editor.form.hidden = !hasItem;
    if (!hasItem) return;

    editor.title.textContent = `Edit ${item.type}`;
    editor.typeSelect.value = item.type;

    for (const part of editor.typedParts) {
      part.hidden = !part.dataset.types.split(" ").includes(item.type);
    }
    for (const input of editor.fields) {
      input.value = item[input.dataset.field] ?? (input.type === "number" ? 0 : "");
    }
  }

  /** Write an edited input back into the selected item (events are bound once, in Start). */
  function onEditorFieldInput(input) {
    const item = state.selected;
    if (!isObject(item)) return;

    const raw = input.value;
    item[input.dataset.field] = input.type === "number" ? (raw.trim() === "" ? null : Number(raw)) : raw;
    reportValidation(refreshTree());
  }


  /* 7. General tab ------------------------------------------------------- */

  /** Read the value of a general setting from its input. */
  function readSetting(control) {
    switch (controlKind(control)) {
      case "checkbox": return control.checked;
      case "list": return control.value.split("\n").map(line => line.trim()).filter(Boolean);  // one entry per line
      case "number": return control.value.trim() === "" ? null : Number(control.value);
      default: return control.value;
    }
  }

  /** Show a stored value in the input of a general setting. */
  function writeSetting(control, value) {
    switch (controlKind(control)) {
      case "checkbox": control.checked = value === true; break;
      case "list": control.value = Array.isArray(value) ? value.join("\n") : ""; break;
      default: control.value = value ?? "";
    }
  }

  /** Fill all inputs of the General tab from state.config.config. */
  function renderGeneral() {
    for (const [key, { control }] of Object.entries(general)) {
      writeSetting(control, state.config.config?.[key]);
    }
    revalidate();
  }

  /** Store an edited input in state.config.config (events are bound once, in Start). */
  function onGeneralInput(key) {
    state.config.config[key] = readSetting(general[key].control);
    reportValidation(revalidate());
  }


  /* 8. Actions ----------------------------------------------------------- */

  function changeSelectedType(type) {
    const old = state.selected;
    if (!old || !TYPES.includes(type)) return;

    const location = findLocation(old);
    if (!location) return;

    const replacement = newItem(type);
    // uniqueId belongs to the application: keep it, but never show or validate it.
    if (Object.hasOwn(old, "uniqueId")) replacement.uniqueId = old.uniqueId;
    // The caption survives every change except to/from a separator.
    if (type !== "separator" && old.type !== "separator") replacement.caption = old.caption ?? "";

    location.list[location.index] = replacement;
    showSelection(replacement, `Item type changed. ${SAVE_REMINDER}`);
  }

  function deleteSelectedItem() {
    if (!state.selected) return;
    if (!confirm("Delete this station and all of its child items?")) return;

    const location = findLocation(state.selected);
    if (!location) return;

    location.list.splice(location.index, 1);
    showSelection(location.parent, `Item deleted. ${SAVE_REMINDER}`);
  }

  async function testSelectedItem() {

    var testStation = {
      "type": editor.typeSelect.value,
    }

    for (const input of editor.fields) {
      if (input.type == "number")
        testStation[input.dataset.field] = Number(input.value);
      else
        testStation[input.dataset.field] = input.value;
    }


    try {
      await fetchJson(API_TEST_STATION, { method: "PUT", body: testStation });
      status.set("Test started", "success");
    } catch (error) {
      status.set(`Test failed: ${error.message}`, "error");
    }
  }





  function addRootItem() {
    if (!isObject(state.config) || !Array.isArray(state.config.stations)) {
      state.config = normalizeConfig({ stations: [] });
    }
    const item = newItem();
    state.config.stations.push(item);
    showSelection(item, "New root item added. Complete its properties and save the configuration.");
  }

  /** Add inside the selected folder, or right after any other selected item. */
  function addItem() {
    const selected = state.selected;
    if (!isObject(selected)) return;

    const item = newItem();
    if (selected.type === "folder") {
      if (!Array.isArray(selected.items)) selected.items = [];
      selected.items.push(item);
    } else {
      const location = findLocation(selected);
      if (!location) return status.set("The selected item could not be located in the tree.", "error");
      location.list.splice(location.index + 1, 0, item);
    }
    showSelection(item, "New item added. Complete its properties and save the configuration.");
  }


  /* 9. Server ------------------------------------------------------------ */

  async function loadConfig() {
    status.set("Loading configuration…");
    try {
      state.config = normalizeConfig(await fetchJson(API_URL));
      state.selected = null;
      state.loaded = true;

      const errors = refreshTree();
      renderEditor();
      renderGeneral();
      if (errors.length) {
        status.set("The loaded configuration has validation errors. Correct them before saving:\n" + errors.join("\n"), "error");
      } else {
        status.set("Configuration loaded.");
      }
    } catch (error) {
      state.loaded = false;
      status.set(`Could not load configuration: ${error.message}`, "error");
    }
  }

  async function saveConfig() {
    if (!state.loaded) {
      return status.set("Load a configuration successfully before saving.", "error");
    }
    if (refreshTree().length) {
      return alert("Validation errors remain. Please correct the items marked in red before saving.");
    }

    status.set("Saving complete configuration…");
    try {
      await fetchJson(API_URL, { method: "PUT", body: state.config });
      status.set("Configuration saved to the server property.", "success");
    } catch (error) {
      status.set(`Save failed: ${error.message}`, "error");
    }
  }

  function imagePreviewItem() {
    const dialog = document.getElementById("image-dialog");
    const image = document.getElementById("image-dialog-preview");
    const imageValue = editor.imageInput.value;
    const query = new URLSearchParams({ image: imageValue });
    const imageUrl = `${API_PREVIEW_IMAGE}?${query.toString()}`;
    image.src = imageUrl;
    dialog.showModal();
  }


  /* 10. Start ------------------------------------------------------------ */

  // Bind every event once; the elements themselves already exist in the HTML.
  $("#add-root").addEventListener("click", addRootItem);
  tree.addItemButton.addEventListener("click", addItem);
  editor.typeSelect.addEventListener("change", () => changeSelectedType(editor.typeSelect.value));
  editor.deleteButton.addEventListener("click", deleteSelectedItem);
  editor.testButton.addEventListener("click", testSelectedItem);
  
  
  editor.image_previewButton.addEventListener("click", imagePreviewItem);
  editor.imagePreview.style.visibility = "hidden";
  editor.imagePreview.onload = () => {
    editor.imagePreview.style.visibility = "visible";
  };
  editor.imagePreview.onerror = () => {
      editor.imagePreview.style.visibility = "hidden";
  };

  editor.fields.forEach(input => input.addEventListener("input", () => onEditorFieldInput(input)));
  Object.keys(general).forEach(key => general[key].control.addEventListener("input", () => onGeneralInput(key)));
  $("#save").addEventListener("click", saveConfig);
  $("#reload").addEventListener("click", () => {
    if (confirm("Discard unsaved changes and reload the configuration?")) loadConfig();
  });

  initTabs($("#tabs"));
  refreshTree();
  renderEditor();
  renderGeneral();
  loadConfig();
})();


