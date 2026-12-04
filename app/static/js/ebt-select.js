/**
 * EBT System — Reusable Searchable Corporate Dropdown Component
 * Enhances <select class="searchable-select"> while keeping the native <select>
 * in the DOM and synchronized for standard form submission and event listeners.
 */
(function () {
  "use strict";

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function enhanceSelect(selectEl) {
    if (!selectEl || selectEl.dataset.ebtSelectInit === "1" || selectEl.multiple) {
      return;
    }
    selectEl.dataset.ebtSelectInit = "1";

    const parent = selectEl.parentNode;
    if (!parent) return;

    const wrapper = document.createElement("div");
    wrapper.className = "ebt-ss-wrapper";
    if (
      selectEl.classList.contains("filter-control") ||
      (selectEl.closest && selectEl.closest(".filter-input-wrap, .reports-input-wrap"))
    ) {
      wrapper.classList.add("ebt-ss-filter");
    }

    parent.insertBefore(wrapper, selectEl);
    wrapper.appendChild(selectEl);
    selectEl.classList.add("ebt-ss-native");

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "ebt-ss-trigger";
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");

    const labelSpan = document.createElement("span");
    labelSpan.className = "ebt-ss-label";

    const caret = document.createElement("span");
    caret.className = "ebt-ss-caret";
    caret.innerHTML = "&#9662;";

    trigger.appendChild(labelSpan);
    trigger.appendChild(caret);
    wrapper.appendChild(trigger);

    const panel = document.createElement("div");
    panel.className = "ebt-ss-panel";
    panel.style.display = "none";

    const searchWrap = document.createElement("div");
    searchWrap.className = "ebt-ss-search-wrap";

    const searchInput = document.createElement("input");
    searchInput.type = "text";
    searchInput.className = "ebt-ss-search";
    searchInput.placeholder =
      selectEl.getAttribute("data-search-placeholder") || "Search options...";
    searchInput.autocomplete = "off";
    searchWrap.appendChild(searchInput);

    const listEl = document.createElement("div");
    listEl.className = "ebt-ss-list";
    listEl.setAttribute("role", "listbox");

    panel.appendChild(searchWrap);
    panel.appendChild(listEl);
    wrapper.appendChild(panel);

    let activeIndex = -1;
    let visibleItems = [];

    function syncTriggerLabel() {
      const idx = selectEl.selectedIndex;
      const opt = idx >= 0 ? selectEl.options[idx] : null;
      const text = opt ? opt.textContent.trim() : "Select...";
      labelSpan.textContent = text;
      trigger.classList.toggle("is-placeholder", !opt || opt.value === "");
    }

    function renderOptions(query) {
      const q = (query || "").trim().toLowerCase();
      listEl.innerHTML = "";
      visibleItems = [];
      activeIndex = -1;

      const options = Array.from(selectEl.options);
      options.forEach(function (opt) {
        if (opt.disabled && opt.value === "") return;
        const text = opt.textContent.trim();
        const extra = (opt.getAttribute("data-keywords") || "").toLowerCase();
        if (q && !text.toLowerCase().includes(q) && !extra.includes(q)) {
          return;
        }

        const item = document.createElement("button");
        item.type = "button";
        item.className = "ebt-ss-option";
        item.setAttribute("role", "option");
        item.dataset.value = opt.value;
        if (opt.disabled) {
          item.disabled = true;
          item.classList.add("is-disabled");
        }
        if (opt.value === selectEl.value) {
          item.classList.add("is-selected");
          item.setAttribute("aria-selected", "true");
        }
        item.innerHTML =
          '<span class="ebt-ss-opt-text">' + escapeHtml(text) + "</span>";

        item.addEventListener("click", function (e) {
          e.preventDefault();
          e.stopPropagation();
          if (opt.disabled) return;
          selectValue(opt.value);
          closePanel();
        });

        listEl.appendChild(item);
        visibleItems.push(item);
      });

      if (visibleItems.length === 0) {
        const empty = document.createElement("div");
        empty.className = "ebt-ss-empty";
        empty.textContent = "No matching options";
        listEl.appendChild(empty);
      }
    }

    function selectValue(val) {
      if (selectEl.value !== val) {
        selectEl.value = val;
        selectEl.dispatchEvent(new Event("change", { bubbles: true }));
      }
      syncTriggerLabel();
    }

    function highlightItem(nextIdx) {
      if (visibleItems.length === 0) return;
      if (nextIdx < 0) nextIdx = visibleItems.length - 1;
      if (nextIdx >= visibleItems.length) nextIdx = 0;
      visibleItems.forEach(function (el) {
        el.classList.remove("is-active");
      });
      activeIndex = nextIdx;
      const target = visibleItems[activeIndex];
      target.classList.add("is-active");
      if (target.scrollIntoView) {
        target.scrollIntoView({ block: "nearest" });
      }
    }

    function openPanel() {
      document.querySelectorAll(".ebt-ss-wrapper.is-open").forEach(function (w) {
        if (w !== wrapper) {
          w.classList.remove("is-open");
          const p = w.querySelector(".ebt-ss-panel");
          const t = w.querySelector(".ebt-ss-trigger");
          if (p) p.style.display = "none";
          if (t) t.setAttribute("aria-expanded", "false");
        }
      });

      wrapper.classList.add("is-open");
      panel.style.display = "block";
      trigger.setAttribute("aria-expanded", "true");
      searchInput.value = "";
      renderOptions("");
      setTimeout(function () {
        searchInput.focus();
      }, 10);
    }

    function closePanel() {
      wrapper.classList.remove("is-open");
      panel.style.display = "none";
      trigger.setAttribute("aria-expanded", "false");
    }

    trigger.addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
      if (selectEl.disabled) return;
      if (wrapper.classList.contains("is-open")) {
        closePanel();
      } else {
        openPanel();
      }
    });

    searchInput.addEventListener("input", function () {
      renderOptions(searchInput.value);
    });

    searchInput.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        highlightItem(activeIndex + 1);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        highlightItem(activeIndex - 1);
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (activeIndex >= 0 && visibleItems[activeIndex]) {
          visibleItems[activeIndex].click();
        } else if (visibleItems.length === 1) {
          visibleItems[0].click();
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        closePanel();
        trigger.focus();
      }
    });

    selectEl.addEventListener("change", syncTriggerLabel);
    selectEl.addEventListener("ebt:refresh", function () {
      syncTriggerLabel();
      if (wrapper.classList.contains("is-open")) {
        renderOptions(searchInput.value);
      }
    });

    const form = selectEl.form;
    if (form) {
      form.addEventListener("reset", function () {
        setTimeout(syncTriggerLabel, 10);
      });
    }

    syncTriggerLabel();
  }

  function initAllSearchableSelects(root) {
    const scope = root || document;
    scope.querySelectorAll("select.searchable-select").forEach(enhanceSelect);
  }

  document.addEventListener("click", function (e) {
    if (!e.target.closest(".ebt-ss-wrapper")) {
      document.querySelectorAll(".ebt-ss-wrapper.is-open").forEach(function (w) {
        w.classList.remove("is-open");
        const p = w.querySelector(".ebt-ss-panel");
        const t = w.querySelector(".ebt-ss-trigger");
        if (p) p.style.display = "none";
        if (t) t.setAttribute("aria-expanded", "false");
      });
    }
  });

  document.addEventListener("DOMContentLoaded", function () {
    initAllSearchableSelects(document);
  });

  window.EBTSearchSelect = {
    init: initAllSearchableSelects,
    enhance: enhanceSelect,
  };
})();
