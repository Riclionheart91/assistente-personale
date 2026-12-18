/* Allineamento alle Human Interface Guidelines iOS: Impostazioni, fogli dal basso, chat. Solo stile e aria, nessuna logica. */
export const CSS = `
/* Impostazioni: liste raggruppate inset */
.page{padding-left:16px;padding-right:16px;box-sizing:border-box}
.sec>.eyebrow,.sec-h .eyebrow{font-size:calc(13px * var(--ts,1));font-weight:400;letter-spacing:0;padding:0 16px 6px;color:var(--sub)}
.list{border-radius:12px}
.list>.row:first-child,.list>.imp-row:first-child{border-radius:12px 12px 0 0}
.list>.row:last-child,.list>.imp-row:last-child{border-radius:0 0 12px 12px}
.list>.row:only-child,.list>.imp-row:only-child{border-radius:12px}
.imp-row,.sw-row,.list .row{min-height:44px;padding:8px 16px;background:var(--card);color:var(--text)}
.imp-row .nm,.sw-row .tt{font-size:max(15px,calc(17px * var(--ts,1)));font-weight:400}
.imp-row .v{color:var(--sub);margin-left:auto;font-size:calc(17px * var(--ts,1))}
.imp-row .chev{color:var(--sub);opacity:.7;margin-left:-4px}
.imp-row:active,.list .row:active{background:var(--field)}
.imp-foot{padding:6px 16px 0;font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub)}
.imp-row.danger,.imp-row.danger .nm,.list .row.danger,.list .row.danger .tt,.btn.danger{color:var(--danger-fg)}
.list select,.imp-row select{min-height:44px;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:10px;padding:0 12px}
/* interruttori stile iOS 51x31, bersaglio 44 */
.sw,.page input[type=checkbox],.sheet input[type=checkbox]{-webkit-appearance:none;appearance:none;position:relative;display:inline-block;flex:none;width:51px;height:31px;min-width:51px;margin:0;padding:0;border:none;border-radius:16px;background:var(--tabsep);transition:background .2s;cursor:pointer}
.sw::before,.page input[type=checkbox]::before,.sheet input[type=checkbox]::before{content:"";position:absolute;inset:-7px -4px}
.sw::after,.page input[type=checkbox]::after,.sheet input[type=checkbox]::after{content:"";position:absolute;top:2px;left:2px;width:27px;height:27px;border:none;border-radius:50%;background:#fff;transform:none;box-shadow:0 2px 4px rgba(0,0,0,.28);transition:left .2s}
.sw[aria-checked="true"],.page input[type=checkbox]:checked,.sheet input[type=checkbox]:checked,.page input[type=checkbox][aria-checked="true"],.sheet input[type=checkbox][aria-checked="true"]{background:var(--accent)}
.sw[aria-checked="true"]::after,.page input[type=checkbox]:checked::after,.sheet input[type=checkbox]:checked::after{left:22px;width:27px;height:27px;border:none;transform:none}
.sw:focus-visible,.page input[type=checkbox]:focus-visible,.sheet input[type=checkbox]:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
/* fogli dal basso */
.modal{background:var(--overlay);-webkit-backdrop-filter:blur(6px);backdrop-filter:blur(6px)}
.sheet{border-radius:20px 20px 0 0;padding:8px 16px calc(16px + env(safe-area-inset-bottom,0px))}
.sheet .grab{width:36px;height:5px;border-radius:3px;background:var(--tabsep);margin:0 auto 10px}
.sheet h2{text-align:center;font-size:calc(17px * var(--ts,1));font-weight:600}
.sheet .btn-row .btn.plain,.sheet>.btn-row>.btn:last-child:not(.primary):not(.danger){background:var(--field);color:var(--accent);border:none;border-radius:12px;min-height:50px;font-weight:600}
@media (min-width:700px){.sheet{border-radius:20px}}
/* chat */
.b{border-radius:18px;padding:8px 14px}
.b.me{background:var(--bme);color:#fff}
.b.ai{background:var(--bai);color:var(--text)}
.composer{padding:8px 16px calc(8px + env(safe-area-inset-bottom,0px));border-top:1px solid var(--sep);background:var(--card)}
.composer .field,.pillfield{font-size:max(16px,calc(17px * var(--ts,1)))}
`;

/* Aria dinamici: role=switch + aria-checked sugli input checkbox, sempre sincronizzati con lo stato. */
export function installa(p, W) {
  const root = p && p.shadowRoot;
  if (!root) return;
  const doc = root.ownerDocument || (W && W.document);
  if (doc && doc.createElement && !root.querySelector("style[data-hig-imp]")) {
    const st = doc.createElement("style");
    st.setAttribute("data-hig-imp", "1");
    st.textContent = CSS;
    root.appendChild(st);
  }
  const sync = (i) => { i.setAttribute("aria-checked", i.checked ? "true" : "false"); };
  const marca = (i) => {
    if (i.type !== "checkbox") return;
    if (i.getAttribute("role") !== "switch") i.setAttribute("role", "switch");
    sync(i);
    if (!i.__hig) { i.__hig = true; i.addEventListener("change", () => sync(i)); }
  };
  const scan = (n) => {
    if (!n || n.nodeType !== 1) return;
    if (n.matches && n.matches("input[type=checkbox]")) marca(n);
    if (n.querySelectorAll) n.querySelectorAll("input[type=checkbox]").forEach(marca);
    if (n.matches && n.matches(".modal,.sheet") && n.getAttribute) {
      const s = n.matches(".sheet") ? n : n.querySelector(".sheet");
      if (s && !s.getAttribute("role")) s.setAttribute("role", "dialog");
      if (s && !s.getAttribute("aria-modal")) s.setAttribute("aria-modal", "true");
    }
  };
  scan(root);
  if (W && W.MutationObserver) {
    new W.MutationObserver((ms) => { for (const m of ms) m.addedNodes.forEach(scan); }).observe(root, { childList: true, subtree: true });
  }
}
