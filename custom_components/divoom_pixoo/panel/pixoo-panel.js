class PixooPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
  }

  connectedCallback() {
    if (this.shadowRoot) return;
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; padding: 24px; max-width: 720px; margin: 0 auto;
                color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
        h1 { font-size: 24px; font-weight: 400; margin: 0 0 16px; }
        form, .options { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; }
        label { display: grid; gap: 4px; font-size: 12px; color: var(--secondary-text-color); }
        label.grow { flex: 1 1 280px; }
        input { font: inherit; font-size: 14px; padding: 8px; border-radius: 6px; min-width: 0;
                border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color); color: inherit; }
        button { font: inherit; font-size: 14px; padding: 8px 14px; border: 0; border-radius: 6px; cursor: pointer;
                 background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
        button.quiet { background: transparent; color: var(--primary-color, #03a9f4); border: 1px solid var(--divider-color, #ccc); }
        button:disabled { opacity: 0.5; cursor: default; }
        #status { min-height: 20px; margin: 12px 0; }
        #status.error { color: var(--error-color, #db4437); }
        .previews { display: flex; flex-wrap: wrap; gap: 24px; margin-bottom: 20px; }
        figure { margin: 0; display: grid; gap: 8px; justify-items: start; }
        figcaption { font-weight: 500; }
        img { width: 256px; height: 256px; image-rendering: pixelated; background: #000; border-radius: 8px; }
        .actions { display: flex; gap: 8px; }
      </style>
      <h1>Pixoo pictures</h1>
      <form>
        <label class="grow">Link to a picture, GIF or Giphy page
          <input id="url" type="url" required placeholder="https://giphy.com/gifs/...">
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
        <div class="options">
          <label>Set <input id="set" value="default" pattern="[a-z0-9_\\-]+" required></label>
          <label>Name <input id="name" pattern="[a-z0-9_\\-]*" placeholder="from the link"></label>
        </div>
      </div>`;

    root.querySelector("form").addEventListener("submit", (event) => {
      event.preventDefault();
      this._preview();
    });
    root.querySelector("#result").addEventListener("click", (event) => {
      const action = event.target.dataset.action;
      if (action) this._act(action, event.target.closest("figure").dataset.bright === "true", event.target);
    });
  }

  _field(id) {
    return this.shadowRoot.querySelector("#" + id).value.trim();
  }

  _status(text, error = false) {
    const status = this.shadowRoot.querySelector("#status");
    status.textContent = text;
    status.classList.toggle("error", error);
  }

  async _preview() {
    const url = this._field("url");
    const speed = this._field("speed") || "1";
    this._shown = { url, speed: Number(speed) };
    this._status("Converting…");
    try {
      const figures = [...this.shadowRoot.querySelectorAll("figure")];
      const blobs = await Promise.all(figures.map(async (figure) => {
        const query = new URLSearchParams({ url, speed, bright: figure.dataset.bright });
        const response = await this._hass.fetchWithAuth(`/api/divoom_pixoo/preview?${query}`);
        if (!response.ok) throw new Error(await response.text());
        return response.blob();
      }));
      figures.forEach((figure, index) => {
        const img = figure.querySelector("img");
        URL.revokeObjectURL(img.src);
        img.src = URL.createObjectURL(blobs[index]);
      });
      this.shadowRoot.querySelector("#result").hidden = false;
      this._status("");
    } catch (error) {
      this._status(error.message, true);
    }
  }

  async _act(action, bright, button) {
    const entity = Object.values(this._hass.entities).find(
      (entry) => entry.platform === "divoom_pixoo" && entry.entity_id.startsWith("sensor."));
    if (!entity) return this._status("No Pixoo display found.", true);
    const { url, speed } = this._shown;
    const target = { entity_id: entity.entity_id };
    button.disabled = true;
    try {
      if (action === "show") {
        await this._hass.callService("divoom_pixoo", "show_message",
          { page_data: { page_type: "picture", image_url: url, bright, speed }, duration: 60 }, target);
        this._status("On the display for 60 seconds.");
      } else {
        const set = this._field("set");
        const name = this._field("name");
        await this._hass.callService("divoom_pixoo", "add_picture",
          { url, set, bright, speed, ...(name && { name }) }, target);
        this._status(`Added to ${set}.`);
      }
    } catch (error) {
      this._status(error.message, true);
    }
    button.disabled = false;
  }
}

customElements.define("pixoo-panel", PixooPanel);
