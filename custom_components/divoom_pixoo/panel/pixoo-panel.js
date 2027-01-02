const FITS = { bars: "Whole picture, black bars", fill: "Crop to fill", trim: "Trim empty border" };

class PixooPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    if (this.shadowRoot && !this._library) this._loadLibrary();
  }

  connectedCallback() {
    if (this.shadowRoot) return;
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; padding: 24px; max-width: 760px; margin: 0 auto;
                color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
        h1 { font-size: 24px; font-weight: 400; margin: 0 0 16px; }
        h2 { font-size: 18px; font-weight: 500; margin: 32px 0 12px; }
        form, .row { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; }
        label { display: grid; gap: 4px; font-size: 12px; color: var(--secondary-text-color); }
        label.grow { flex: 1 1 280px; }
        input, select { font: inherit; font-size: 14px; padding: 8px; border-radius: 6px; min-width: 0;
                border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color); color: inherit; }
        button { font: inherit; font-size: 14px; padding: 8px 14px; border: 0; border-radius: 6px; cursor: pointer;
                 background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
        button.quiet { background: transparent; color: var(--primary-color, #03a9f4); border: 1px solid var(--divider-color, #ccc); }
        button.danger { color: var(--error-color, #db4437); }
        button:disabled { opacity: 0.5; cursor: default; }
        #status { min-height: 20px; margin: 12px 0; }
        #status.error { color: var(--error-color, #db4437); }
        .previews { display: flex; flex-wrap: wrap; gap: 24px; margin-bottom: 20px; }
        figure { margin: 0; display: grid; gap: 8px; justify-items: start; }
        figcaption { font-weight: 500; overflow-wrap: anywhere; }
        img { image-rendering: pixelated; background: #000; border-radius: 8px; }
        .previews img { width: 256px; height: 256px; }
        .actions { display: flex; flex-wrap: wrap; gap: 8px; }
        #pictures { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 20px; margin-top: 16px; }
        #pictures img { width: 128px; height: 128px; }
        #pictures button, #pictures select { font-size: 12px; padding: 4px 8px; }
        #pictures figcaption { font-weight: 400; font-size: 13px; }
      </style>
      <h1>Pixoo pictures</h1>
      <form>
        <label class="grow">Link to a picture, GIF, or a Giphy or Tenor page
          <input id="url" type="url" required placeholder="https://giphy.com/gifs/...">
        </label>
        <label>Fit
          <select id="fit">${Object.entries(FITS).map(([value, text]) => `<option value="${value}">${text}</option>`).join("")}</select>
        </label>
        <label>Speed
          <input id="speed" type="number" min="0.1" max="10" step="0.1" value="1" style="width: 5em">
        </label>
        <button>Preview</button>
      </form>
      <p id="status" role="status"></p>
      <div id="result" hidden>
        <div class="previews">
          ${["false", "true"].map((bright) => `
            <figure data-bright="${bright}">
              <figcaption>${bright === "true" ? "Bright" : "Plain"}</figcaption>
              <img alt="${bright === "true" ? "Bright" : "Plain"} preview at 64 by 64">
              <div class="actions">
                <button data-action="add">Add to set</button>
                <button data-action="show" class="quiet">Show on display</button>
              </div>
            </figure>`).join("")}
        </div>
        <div class="row">
          <label>Add to set (existing or new)
            <input id="set" list="sets" value="default" pattern="[a-z0-9_\\-]+" required>
            <datalist id="sets"></datalist>
          </label>
          <label>Name <input id="name" pattern="[a-z0-9_\\-]*" placeholder="from the link"></label>
        </div>
      </div>
      <h2>Library</h2>
      <div class="row">
        <label>Set <select id="browse"></select></label>
        <button id="use" class="quiet">Play this set on the display</button>
      </div>
      <div id="pictures"></div>`;

    root.querySelector("form").addEventListener("submit", (event) => {
      event.preventDefault();
      this._preview();
    });
    root.querySelector("#result").addEventListener("click", (event) => {
      const action = event.target.dataset.action;
      if (action) this._run(event.target, () => this._fromLink(action, event.target.closest("figure").dataset.bright === "true"));
    });
    root.querySelector("#browse").addEventListener("change", () => this._showSet());
    root.querySelector("#use").addEventListener("click", (event) => this._run(event.target, () => this._useSet()));
    root.querySelector("#pictures").addEventListener("click", (event) => {
      const action = event.target.dataset.action;
      if (action) this._run(event.target, () => this._fromLibrary(action, event.target.closest("figure").dataset.file));
    });
    root.querySelector("#pictures").addEventListener("change", (event) => {
      if (event.target.value) this._run(event.target, () => this._fromLibrary("move", event.target.closest("figure").dataset.file, event.target.value));
    });
    if (this._hass) this._loadLibrary();
  }

  _el(id) {
    return this.shadowRoot.querySelector("#" + id);
  }

  _status(text, error = false) {
    this._el("status").textContent = text;
    this._el("status").classList.toggle("error", error);
  }

  _entity(domain) {
    return Object.values(this._hass.entities).find(
      (entry) => entry.platform === "divoom_pixoo" && entry.entity_id.startsWith(domain + "."));
  }

  _call(service, data) {
    const entity = this._entity("sensor");
    if (!entity) throw new Error("No Pixoo display found.");
    return this._hass.callService("divoom_pixoo", service, data, { entity_id: entity.entity_id });
  }

  // Runs one button's work with the button disabled, and reports a failure in the status line.
  async _run(control, work) {
    control.disabled = true;
    try {
      await work();
    } catch (error) {
      this._status(error.message, true);
    }
    control.disabled = false;
  }

  async _fetch(path) {
    const response = await this._hass.fetchWithAuth(path);
    if (!response.ok) throw new Error(await response.text());
    return response;
  }

  async _preview() {
    const shown = { url: this._el("url").value.trim(), speed: Number(this._el("speed").value) || 1, fit: this._el("fit").value };
    this._status("Converting…");
    try {
      const figures = [...this.shadowRoot.querySelectorAll(".previews figure")];
      const blobs = await Promise.all(figures.map(async (figure) =>
        (await this._fetch(`/api/divoom_pixoo/preview?${new URLSearchParams({ ...shown, bright: figure.dataset.bright })}`)).blob()));
      figures.forEach((figure, index) => {
        const img = figure.querySelector("img");
        URL.revokeObjectURL(img.src);
        img.src = URL.createObjectURL(blobs[index]);
      });
      this._shown = shown;
      this._el("result").hidden = false;
      this._status("");
    } catch (error) {
      this._status(error.message, true);
    }
  }

  async _fromLink(action, bright) {
    const { url, speed, fit } = this._shown;
    if (action === "show") {
      await this._call("show_message", { page_data: { page_type: "picture", image_url: url, bright, speed, fit }, duration: 60 });
      return this._status("On the display for 60 seconds.");
    }
    const set = this._el("set").value.trim();
    const name = this._el("name").value.trim();
    await this._call("add_picture", { url, set, bright, speed, fit, ...(name && { name }) });
    await this._loadLibrary(set);
    this._status(`Added to ${set}.`);
  }

  async _fromLibrary(action, file, toSet) {
    const set = this._el("browse").value;
    if (action === "show") {
      await this._call("show_message", { page_data: { page_type: "picture", image_path: `${this._library.root}/${set}/${file}` }, duration: 60 });
      return this._status("On the display for 60 seconds.");
    }
    if (action === "remove") {
      if (!confirm(`Remove ${file} from ${set}? This cannot be undone.`)) return;
      await this._call("remove_picture", { set, name: file });
      this._status(`Removed ${file}.`);
    } else {
      await this._call("move_picture", { set, name: file, to_set: toSet });
      this._status(`Moved ${file} to ${toSet}.`);
    }
    await this._loadLibrary(set);
  }

  async _useSet() {
    const select = this._entity("select");
    if (!select) throw new Error("No Picture set entity found.");
    const option = this._el("browse").value;
    await this._hass.callService("select", "select_option", { option }, { entity_id: select.entity_id });
    this._status(`The display now plays ${option}.`);
  }

  async _loadLibrary(selected) {
    this._library = this._library || { root: "", sets: {} };
    try {
      this._library = await (await this._fetch("/api/divoom_pixoo/library")).json();
    } catch (error) {
      return this._status(error.message, true);
    }
    const names = Object.keys(this._library.sets);
    const browse = this._el("browse");
    const keep = selected || browse.value;
    browse.innerHTML = names.map((name) => `<option>${name}</option>`).join("");
    if (names.includes(keep)) browse.value = keep;
    this._el("sets").innerHTML = browse.innerHTML;
    await this._showSet();
  }

  async _showSet() {
    const set = this._el("browse").value;
    const files = this._library.sets[set] || [];
    const others = Object.keys(this._library.sets).filter((name) => name !== set);
    const pictures = this._el("pictures");
    pictures.querySelectorAll("img").forEach((img) => URL.revokeObjectURL(img.src));
    pictures.textContent = files.length ? "" : "No pictures in this set yet.";
    for (const file of files) {
      const figure = document.createElement("figure");
      figure.dataset.file = file;
      figure.innerHTML = `
        <img alt="">
        <figcaption></figcaption>
        <div class="actions">
          <button data-action="show" class="quiet">Show</button>
          <button data-action="remove" class="quiet danger">Remove</button>
          <select aria-label="Move to another set"><option value="">Move to…</option>${others.map((name) => `<option>${name}</option>`).join("")}</select>
        </div>`;
      figure.querySelector("figcaption").textContent = file;
      figure.querySelector("img").alt = file;
      pictures.append(figure);
      this._fetch(`/api/divoom_pixoo/picture/${set}/${encodeURIComponent(file)}`)
        .then((response) => response.blob())
        .then((blob) => { figure.querySelector("img").src = URL.createObjectURL(blob); })
        .catch(() => {});
    }
  }
}

customElements.define("pixoo-panel", PixooPanel);
