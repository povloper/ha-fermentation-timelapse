var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __decorateClass = (decorators, target, key, kind) => {
  var result = kind > 1 ? void 0 : kind ? __getOwnPropDesc(target, key) : target;
  for (var i7 = decorators.length - 1, decorator; i7 >= 0; i7--)
    if (decorator = decorators[i7])
      result = (kind ? decorator(target, key, result) : decorator(result)) || result;
  if (kind && result) __defProp(target, key, result);
  return result;
};

// node_modules/@lit/reactive-element/css-tag.js
var t = globalThis;
var e = t.ShadowRoot && (void 0 === t.ShadyCSS || t.ShadyCSS.nativeShadow) && "adoptedStyleSheets" in Document.prototype && "replace" in CSSStyleSheet.prototype;
var s = /* @__PURE__ */ Symbol();
var o = /* @__PURE__ */ new WeakMap();
var n = class {
  constructor(t6, e6, o7) {
    if (this._$cssResult$ = true, o7 !== s) throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");
    this.cssText = t6, this.t = e6;
  }
  get styleSheet() {
    let t6 = this.o;
    const s5 = this.t;
    if (e && void 0 === t6) {
      const e6 = void 0 !== s5 && 1 === s5.length;
      e6 && (t6 = o.get(s5)), void 0 === t6 && ((this.o = t6 = new CSSStyleSheet()).replaceSync(this.cssText), e6 && o.set(s5, t6));
    }
    return t6;
  }
  toString() {
    return this.cssText;
  }
};
var r = (t6) => new n("string" == typeof t6 ? t6 : t6 + "", void 0, s);
var i = (t6, ...e6) => {
  const o7 = 1 === t6.length ? t6[0] : e6.reduce((e7, s5, o8) => e7 + ((t7) => {
    if (true === t7._$cssResult$) return t7.cssText;
    if ("number" == typeof t7) return t7;
    throw Error("Value passed to 'css' function must be a 'css' function result: " + t7 + ". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.");
  })(s5) + t6[o8 + 1], t6[0]);
  return new n(o7, t6, s);
};
var S = (s5, o7) => {
  if (e) s5.adoptedStyleSheets = o7.map((t6) => t6 instanceof CSSStyleSheet ? t6 : t6.styleSheet);
  else for (const e6 of o7) {
    const o8 = document.createElement("style"), n6 = t.litNonce;
    void 0 !== n6 && o8.setAttribute("nonce", n6), o8.textContent = e6.cssText, s5.appendChild(o8);
  }
};
var c = e ? (t6) => t6 : (t6) => t6 instanceof CSSStyleSheet ? ((t7) => {
  let e6 = "";
  for (const s5 of t7.cssRules) e6 += s5.cssText;
  return r(e6);
})(t6) : t6;

// node_modules/@lit/reactive-element/reactive-element.js
var { is: i2, defineProperty: e2, getOwnPropertyDescriptor: h, getOwnPropertyNames: r2, getOwnPropertySymbols: o2, getPrototypeOf: n2 } = Object;
var a = globalThis;
var c2 = a.trustedTypes;
var l = c2 ? c2.emptyScript : "";
var p = a.reactiveElementPolyfillSupport;
var d = (t6, s5) => t6;
var u = { toAttribute(t6, s5) {
  switch (s5) {
    case Boolean:
      t6 = t6 ? l : null;
      break;
    case Object:
    case Array:
      t6 = null == t6 ? t6 : JSON.stringify(t6);
  }
  return t6;
}, fromAttribute(t6, s5) {
  let i7 = t6;
  switch (s5) {
    case Boolean:
      i7 = null !== t6;
      break;
    case Number:
      i7 = null === t6 ? null : Number(t6);
      break;
    case Object:
    case Array:
      try {
        i7 = JSON.parse(t6);
      } catch (t7) {
        i7 = null;
      }
  }
  return i7;
} };
var f = (t6, s5) => !i2(t6, s5);
var b = { attribute: true, type: String, converter: u, reflect: false, useDefault: false, hasChanged: f };
Symbol.metadata ??= /* @__PURE__ */ Symbol("metadata"), a.litPropertyMetadata ??= /* @__PURE__ */ new WeakMap();
var y = class extends HTMLElement {
  static addInitializer(t6) {
    this._$Ei(), (this.l ??= []).push(t6);
  }
  static get observedAttributes() {
    return this.finalize(), this._$Eh && [...this._$Eh.keys()];
  }
  static createProperty(t6, s5 = b) {
    if (s5.state && (s5.attribute = false), this._$Ei(), this.prototype.hasOwnProperty(t6) && ((s5 = Object.create(s5)).wrapped = true), this.elementProperties.set(t6, s5), !s5.noAccessor) {
      const i7 = /* @__PURE__ */ Symbol(), h4 = this.getPropertyDescriptor(t6, i7, s5);
      void 0 !== h4 && e2(this.prototype, t6, h4);
    }
  }
  static getPropertyDescriptor(t6, s5, i7) {
    const { get: e6, set: r8 } = h(this.prototype, t6) ?? { get() {
      return this[s5];
    }, set(t7) {
      this[s5] = t7;
    } };
    return { get: e6, set(s6) {
      const h4 = e6?.call(this);
      r8?.call(this, s6), this.requestUpdate(t6, h4, i7);
    }, configurable: true, enumerable: true };
  }
  static getPropertyOptions(t6) {
    return this.elementProperties.get(t6) ?? b;
  }
  static _$Ei() {
    if (this.hasOwnProperty(d("elementProperties"))) return;
    const t6 = n2(this);
    t6.finalize(), void 0 !== t6.l && (this.l = [...t6.l]), this.elementProperties = new Map(t6.elementProperties);
  }
  static finalize() {
    if (this.hasOwnProperty(d("finalized"))) return;
    if (this.finalized = true, this._$Ei(), this.hasOwnProperty(d("properties"))) {
      const t7 = this.properties, s5 = [...r2(t7), ...o2(t7)];
      for (const i7 of s5) this.createProperty(i7, t7[i7]);
    }
    const t6 = this[Symbol.metadata];
    if (null !== t6) {
      const s5 = litPropertyMetadata.get(t6);
      if (void 0 !== s5) for (const [t7, i7] of s5) this.elementProperties.set(t7, i7);
    }
    this._$Eh = /* @__PURE__ */ new Map();
    for (const [t7, s5] of this.elementProperties) {
      const i7 = this._$Eu(t7, s5);
      void 0 !== i7 && this._$Eh.set(i7, t7);
    }
    this.elementStyles = this.finalizeStyles(this.styles);
  }
  static finalizeStyles(s5) {
    const i7 = [];
    if (Array.isArray(s5)) {
      const e6 = new Set(s5.flat(1 / 0).reverse());
      for (const s6 of e6) i7.unshift(c(s6));
    } else void 0 !== s5 && i7.push(c(s5));
    return i7;
  }
  static _$Eu(t6, s5) {
    const i7 = s5.attribute;
    return false === i7 ? void 0 : "string" == typeof i7 ? i7 : "string" == typeof t6 ? t6.toLowerCase() : void 0;
  }
  constructor() {
    super(), this._$Ep = void 0, this.isUpdatePending = false, this.hasUpdated = false, this._$Em = null, this._$Ev();
  }
  _$Ev() {
    this._$ES = new Promise((t6) => this.enableUpdating = t6), this._$AL = /* @__PURE__ */ new Map(), this._$E_(), this.requestUpdate(), this.constructor.l?.forEach((t6) => t6(this));
  }
  addController(t6) {
    (this._$EO ??= /* @__PURE__ */ new Set()).add(t6), void 0 !== this.renderRoot && this.isConnected && t6.hostConnected?.();
  }
  removeController(t6) {
    this._$EO?.delete(t6);
  }
  _$E_() {
    const t6 = /* @__PURE__ */ new Map(), s5 = this.constructor.elementProperties;
    for (const i7 of s5.keys()) this.hasOwnProperty(i7) && (t6.set(i7, this[i7]), delete this[i7]);
    t6.size > 0 && (this._$Ep = t6);
  }
  createRenderRoot() {
    const t6 = this.shadowRoot ?? this.attachShadow(this.constructor.shadowRootOptions);
    return S(t6, this.constructor.elementStyles), t6;
  }
  connectedCallback() {
    this.renderRoot ??= this.createRenderRoot(), this.enableUpdating(true), this._$EO?.forEach((t6) => t6.hostConnected?.());
  }
  enableUpdating(t6) {
  }
  disconnectedCallback() {
    this._$EO?.forEach((t6) => t6.hostDisconnected?.());
  }
  attributeChangedCallback(t6, s5, i7) {
    this._$AK(t6, i7);
  }
  _$ET(t6, s5) {
    const i7 = this.constructor.elementProperties.get(t6), e6 = this.constructor._$Eu(t6, i7);
    if (void 0 !== e6 && true === i7.reflect) {
      const h4 = (void 0 !== i7.converter?.toAttribute ? i7.converter : u).toAttribute(s5, i7.type);
      this._$Em = t6, null == h4 ? this.removeAttribute(e6) : this.setAttribute(e6, h4), this._$Em = null;
    }
  }
  _$AK(t6, s5) {
    const i7 = this.constructor, e6 = i7._$Eh.get(t6);
    if (void 0 !== e6 && this._$Em !== e6) {
      const t7 = i7.getPropertyOptions(e6), h4 = "function" == typeof t7.converter ? { fromAttribute: t7.converter } : void 0 !== t7.converter?.fromAttribute ? t7.converter : u;
      this._$Em = e6;
      const r8 = h4.fromAttribute(s5, t7.type);
      this[e6] = r8 ?? this._$Ej?.get(e6) ?? r8, this._$Em = null;
    }
  }
  requestUpdate(t6, s5, i7, e6 = false, h4) {
    if (void 0 !== t6) {
      const r8 = this.constructor;
      if (false === e6 && (h4 = this[t6]), i7 ??= r8.getPropertyOptions(t6), !((i7.hasChanged ?? f)(h4, s5) || i7.useDefault && i7.reflect && h4 === this._$Ej?.get(t6) && !this.hasAttribute(r8._$Eu(t6, i7)))) return;
      this.C(t6, s5, i7);
    }
    false === this.isUpdatePending && (this._$ES = this._$EP());
  }
  C(t6, s5, { useDefault: i7, reflect: e6, wrapped: h4 }, r8) {
    i7 && !(this._$Ej ??= /* @__PURE__ */ new Map()).has(t6) && (this._$Ej.set(t6, r8 ?? s5 ?? this[t6]), true !== h4 || void 0 !== r8) || (this._$AL.has(t6) || (this.hasUpdated || i7 || (s5 = void 0), this._$AL.set(t6, s5)), true === e6 && this._$Em !== t6 && (this._$Eq ??= /* @__PURE__ */ new Set()).add(t6));
  }
  async _$EP() {
    this.isUpdatePending = true;
    try {
      await this._$ES;
    } catch (t7) {
      Promise.reject(t7);
    }
    const t6 = this.scheduleUpdate();
    return null != t6 && await t6, !this.isUpdatePending;
  }
  scheduleUpdate() {
    return this.performUpdate();
  }
  performUpdate() {
    if (!this.isUpdatePending) return;
    if (!this.hasUpdated) {
      if (this.renderRoot ??= this.createRenderRoot(), this._$Ep) {
        for (const [t8, s6] of this._$Ep) this[t8] = s6;
        this._$Ep = void 0;
      }
      const t7 = this.constructor.elementProperties;
      if (t7.size > 0) for (const [s6, i7] of t7) {
        const { wrapped: t8 } = i7, e6 = this[s6];
        true !== t8 || this._$AL.has(s6) || void 0 === e6 || this.C(s6, void 0, i7, e6);
      }
    }
    let t6 = false;
    const s5 = this._$AL;
    try {
      t6 = this.shouldUpdate(s5), t6 ? (this.willUpdate(s5), this._$EO?.forEach((t7) => t7.hostUpdate?.()), this.update(s5)) : this._$EM();
    } catch (s6) {
      throw t6 = false, this._$EM(), s6;
    }
    t6 && this._$AE(s5);
  }
  willUpdate(t6) {
  }
  _$AE(t6) {
    this._$EO?.forEach((t7) => t7.hostUpdated?.()), this.hasUpdated || (this.hasUpdated = true, this.firstUpdated(t6)), this.updated(t6);
  }
  _$EM() {
    this._$AL = /* @__PURE__ */ new Map(), this.isUpdatePending = false;
  }
  get updateComplete() {
    return this.getUpdateComplete();
  }
  getUpdateComplete() {
    return this._$ES;
  }
  shouldUpdate(t6) {
    return true;
  }
  update(t6) {
    this._$Eq &&= this._$Eq.forEach((t7) => this._$ET(t7, this[t7])), this._$EM();
  }
  updated(t6) {
  }
  firstUpdated(t6) {
  }
};
y.elementStyles = [], y.shadowRootOptions = { mode: "open" }, y[d("elementProperties")] = /* @__PURE__ */ new Map(), y[d("finalized")] = /* @__PURE__ */ new Map(), p?.({ ReactiveElement: y }), (a.reactiveElementVersions ??= []).push("2.1.2");

// node_modules/lit-html/lit-html.js
var t2 = globalThis;
var i3 = (t6) => t6;
var s2 = t2.trustedTypes;
var e3 = s2 ? s2.createPolicy("lit-html", { createHTML: (t6) => t6 }) : void 0;
var h2 = "$lit$";
var o3 = `lit$${Math.random().toFixed(9).slice(2)}$`;
var n3 = "?" + o3;
var r3 = `<${n3}>`;
var l2 = document;
var c3 = () => l2.createComment("");
var a2 = (t6) => null === t6 || "object" != typeof t6 && "function" != typeof t6;
var u2 = Array.isArray;
var d2 = (t6) => u2(t6) || "function" == typeof t6?.[Symbol.iterator];
var f2 = "[ 	\n\f\r]";
var v = /<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g;
var _ = /-->/g;
var m = />/g;
var p2 = RegExp(`>|${f2}(?:([^\\s"'>=/]+)(${f2}*=${f2}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`, "g");
var g = /'/g;
var $ = /"/g;
var y2 = /^(?:script|style|textarea|title)$/i;
var x = (t6) => (i7, ...s5) => ({ _$litType$: t6, strings: i7, values: s5 });
var b2 = x(1);
var w = x(2);
var T = x(3);
var E = /* @__PURE__ */ Symbol.for("lit-noChange");
var A = /* @__PURE__ */ Symbol.for("lit-nothing");
var C = /* @__PURE__ */ new WeakMap();
var P = l2.createTreeWalker(l2, 129);
function V(t6, i7) {
  if (!u2(t6) || !t6.hasOwnProperty("raw")) throw Error("invalid template strings array");
  return void 0 !== e3 ? e3.createHTML(i7) : i7;
}
var N = (t6, i7) => {
  const s5 = t6.length - 1, e6 = [];
  let n6, l3 = 2 === i7 ? "<svg>" : 3 === i7 ? "<math>" : "", c5 = v;
  for (let i8 = 0; i8 < s5; i8++) {
    const s6 = t6[i8];
    let a3, u3, d3 = -1, f4 = 0;
    for (; f4 < s6.length && (c5.lastIndex = f4, u3 = c5.exec(s6), null !== u3); ) f4 = c5.lastIndex, c5 === v ? "!--" === u3[1] ? c5 = _ : void 0 !== u3[1] ? c5 = m : void 0 !== u3[2] ? (y2.test(u3[2]) && (n6 = RegExp("</" + u3[2], "g")), c5 = p2) : void 0 !== u3[3] && (c5 = p2) : c5 === p2 ? ">" === u3[0] ? (c5 = n6 ?? v, d3 = -1) : void 0 === u3[1] ? d3 = -2 : (d3 = c5.lastIndex - u3[2].length, a3 = u3[1], c5 = void 0 === u3[3] ? p2 : '"' === u3[3] ? $ : g) : c5 === $ || c5 === g ? c5 = p2 : c5 === _ || c5 === m ? c5 = v : (c5 = p2, n6 = void 0);
    const x2 = c5 === p2 && t6[i8 + 1].startsWith("/>") ? " " : "";
    l3 += c5 === v ? s6 + r3 : d3 >= 0 ? (e6.push(a3), s6.slice(0, d3) + h2 + s6.slice(d3) + o3 + x2) : s6 + o3 + (-2 === d3 ? i8 : x2);
  }
  return [V(t6, l3 + (t6[s5] || "<?>") + (2 === i7 ? "</svg>" : 3 === i7 ? "</math>" : "")), e6];
};
var S2 = class _S {
  constructor({ strings: t6, _$litType$: i7 }, e6) {
    let r8;
    this.parts = [];
    let l3 = 0, a3 = 0;
    const u3 = t6.length - 1, d3 = this.parts, [f4, v2] = N(t6, i7);
    if (this.el = _S.createElement(f4, e6), P.currentNode = this.el.content, 2 === i7 || 3 === i7) {
      const t7 = this.el.content.firstChild;
      t7.replaceWith(...t7.childNodes);
    }
    for (; null !== (r8 = P.nextNode()) && d3.length < u3; ) {
      if (1 === r8.nodeType) {
        if (r8.hasAttributes()) for (const t7 of r8.getAttributeNames()) if (t7.endsWith(h2)) {
          const i8 = v2[a3++], s5 = r8.getAttribute(t7).split(o3), e7 = /([.?@])?(.*)/.exec(i8);
          d3.push({ type: 1, index: l3, name: e7[2], strings: s5, ctor: "." === e7[1] ? I : "?" === e7[1] ? L : "@" === e7[1] ? z : H }), r8.removeAttribute(t7);
        } else t7.startsWith(o3) && (d3.push({ type: 6, index: l3 }), r8.removeAttribute(t7));
        if (y2.test(r8.tagName)) {
          const t7 = r8.textContent.split(o3), i8 = t7.length - 1;
          if (i8 > 0) {
            r8.textContent = s2 ? s2.emptyScript : "";
            for (let s5 = 0; s5 < i8; s5++) r8.append(t7[s5], c3()), P.nextNode(), d3.push({ type: 2, index: ++l3 });
            r8.append(t7[i8], c3());
          }
        }
      } else if (8 === r8.nodeType) if (r8.data === n3) d3.push({ type: 2, index: l3 });
      else {
        let t7 = -1;
        for (; -1 !== (t7 = r8.data.indexOf(o3, t7 + 1)); ) d3.push({ type: 7, index: l3 }), t7 += o3.length - 1;
      }
      l3++;
    }
  }
  static createElement(t6, i7) {
    const s5 = l2.createElement("template");
    return s5.innerHTML = t6, s5;
  }
};
function M(t6, i7, s5 = t6, e6) {
  if (i7 === E) return i7;
  let h4 = void 0 !== e6 ? s5._$Co?.[e6] : s5._$Cl;
  const o7 = a2(i7) ? void 0 : i7._$litDirective$;
  return h4?.constructor !== o7 && (h4?._$AO?.(false), void 0 === o7 ? h4 = void 0 : (h4 = new o7(t6), h4._$AT(t6, s5, e6)), void 0 !== e6 ? (s5._$Co ??= [])[e6] = h4 : s5._$Cl = h4), void 0 !== h4 && (i7 = M(t6, h4._$AS(t6, i7.values), h4, e6)), i7;
}
var R = class {
  constructor(t6, i7) {
    this._$AV = [], this._$AN = void 0, this._$AD = t6, this._$AM = i7;
  }
  get parentNode() {
    return this._$AM.parentNode;
  }
  get _$AU() {
    return this._$AM._$AU;
  }
  u(t6) {
    const { el: { content: i7 }, parts: s5 } = this._$AD, e6 = (t6?.creationScope ?? l2).importNode(i7, true);
    P.currentNode = e6;
    let h4 = P.nextNode(), o7 = 0, n6 = 0, r8 = s5[0];
    for (; void 0 !== r8; ) {
      if (o7 === r8.index) {
        let i8;
        2 === r8.type ? i8 = new k(h4, h4.nextSibling, this, t6) : 1 === r8.type ? i8 = new r8.ctor(h4, r8.name, r8.strings, this, t6) : 6 === r8.type && (i8 = new Z(h4, this, t6)), this._$AV.push(i8), r8 = s5[++n6];
      }
      o7 !== r8?.index && (h4 = P.nextNode(), o7++);
    }
    return P.currentNode = l2, e6;
  }
  p(t6) {
    let i7 = 0;
    for (const s5 of this._$AV) void 0 !== s5 && (void 0 !== s5.strings ? (s5._$AI(t6, s5, i7), i7 += s5.strings.length - 2) : s5._$AI(t6[i7])), i7++;
  }
};
var k = class _k {
  get _$AU() {
    return this._$AM?._$AU ?? this._$Cv;
  }
  constructor(t6, i7, s5, e6) {
    this.type = 2, this._$AH = A, this._$AN = void 0, this._$AA = t6, this._$AB = i7, this._$AM = s5, this.options = e6, this._$Cv = e6?.isConnected ?? true;
  }
  get parentNode() {
    let t6 = this._$AA.parentNode;
    const i7 = this._$AM;
    return void 0 !== i7 && 11 === t6?.nodeType && (t6 = i7.parentNode), t6;
  }
  get startNode() {
    return this._$AA;
  }
  get endNode() {
    return this._$AB;
  }
  _$AI(t6, i7 = this) {
    t6 = M(this, t6, i7), a2(t6) ? t6 === A || null == t6 || "" === t6 ? (this._$AH !== A && this._$AR(), this._$AH = A) : t6 !== this._$AH && t6 !== E && this._(t6) : void 0 !== t6._$litType$ ? this.$(t6) : void 0 !== t6.nodeType ? this.T(t6) : d2(t6) ? this.k(t6) : this._(t6);
  }
  O(t6) {
    return this._$AA.parentNode.insertBefore(t6, this._$AB);
  }
  T(t6) {
    this._$AH !== t6 && (this._$AR(), this._$AH = this.O(t6));
  }
  _(t6) {
    this._$AH !== A && a2(this._$AH) ? this._$AA.nextSibling.data = t6 : this.T(l2.createTextNode(t6)), this._$AH = t6;
  }
  $(t6) {
    const { values: i7, _$litType$: s5 } = t6, e6 = "number" == typeof s5 ? this._$AC(t6) : (void 0 === s5.el && (s5.el = S2.createElement(V(s5.h, s5.h[0]), this.options)), s5);
    if (this._$AH?._$AD === e6) this._$AH.p(i7);
    else {
      const t7 = new R(e6, this), s6 = t7.u(this.options);
      t7.p(i7), this.T(s6), this._$AH = t7;
    }
  }
  _$AC(t6) {
    let i7 = C.get(t6.strings);
    return void 0 === i7 && C.set(t6.strings, i7 = new S2(t6)), i7;
  }
  k(t6) {
    u2(this._$AH) || (this._$AH = [], this._$AR());
    const i7 = this._$AH;
    let s5, e6 = 0;
    for (const h4 of t6) e6 === i7.length ? i7.push(s5 = new _k(this.O(c3()), this.O(c3()), this, this.options)) : s5 = i7[e6], s5._$AI(h4), e6++;
    e6 < i7.length && (this._$AR(s5 && s5._$AB.nextSibling, e6), i7.length = e6);
  }
  _$AR(t6 = this._$AA.nextSibling, s5) {
    for (this._$AP?.(false, true, s5); t6 !== this._$AB; ) {
      const s6 = i3(t6).nextSibling;
      i3(t6).remove(), t6 = s6;
    }
  }
  setConnected(t6) {
    void 0 === this._$AM && (this._$Cv = t6, this._$AP?.(t6));
  }
};
var H = class {
  get tagName() {
    return this.element.tagName;
  }
  get _$AU() {
    return this._$AM._$AU;
  }
  constructor(t6, i7, s5, e6, h4) {
    this.type = 1, this._$AH = A, this._$AN = void 0, this.element = t6, this.name = i7, this._$AM = e6, this.options = h4, s5.length > 2 || "" !== s5[0] || "" !== s5[1] ? (this._$AH = Array(s5.length - 1).fill(new String()), this.strings = s5) : this._$AH = A;
  }
  _$AI(t6, i7 = this, s5, e6) {
    const h4 = this.strings;
    let o7 = false;
    if (void 0 === h4) t6 = M(this, t6, i7, 0), o7 = !a2(t6) || t6 !== this._$AH && t6 !== E, o7 && (this._$AH = t6);
    else {
      const e7 = t6;
      let n6, r8;
      for (t6 = h4[0], n6 = 0; n6 < h4.length - 1; n6++) r8 = M(this, e7[s5 + n6], i7, n6), r8 === E && (r8 = this._$AH[n6]), o7 ||= !a2(r8) || r8 !== this._$AH[n6], r8 === A ? t6 = A : t6 !== A && (t6 += (r8 ?? "") + h4[n6 + 1]), this._$AH[n6] = r8;
    }
    o7 && !e6 && this.j(t6);
  }
  j(t6) {
    t6 === A ? this.element.removeAttribute(this.name) : this.element.setAttribute(this.name, t6 ?? "");
  }
};
var I = class extends H {
  constructor() {
    super(...arguments), this.type = 3;
  }
  j(t6) {
    this.element[this.name] = t6 === A ? void 0 : t6;
  }
};
var L = class extends H {
  constructor() {
    super(...arguments), this.type = 4;
  }
  j(t6) {
    this.element.toggleAttribute(this.name, !!t6 && t6 !== A);
  }
};
var z = class extends H {
  constructor(t6, i7, s5, e6, h4) {
    super(t6, i7, s5, e6, h4), this.type = 5;
  }
  _$AI(t6, i7 = this) {
    if ((t6 = M(this, t6, i7, 0) ?? A) === E) return;
    const s5 = this._$AH, e6 = t6 === A && s5 !== A || t6.capture !== s5.capture || t6.once !== s5.once || t6.passive !== s5.passive, h4 = t6 !== A && (s5 === A || e6);
    e6 && this.element.removeEventListener(this.name, this, s5), h4 && this.element.addEventListener(this.name, this, t6), this._$AH = t6;
  }
  handleEvent(t6) {
    "function" == typeof this._$AH ? this._$AH.call(this.options?.host ?? this.element, t6) : this._$AH.handleEvent(t6);
  }
};
var Z = class {
  constructor(t6, i7, s5) {
    this.element = t6, this.type = 6, this._$AN = void 0, this._$AM = i7, this.options = s5;
  }
  get _$AU() {
    return this._$AM._$AU;
  }
  _$AI(t6) {
    M(this, t6);
  }
};
var j = { M: h2, P: o3, A: n3, C: 1, L: N, R, D: d2, V: M, I: k, H, N: L, U: z, B: I, F: Z };
var B = t2.litHtmlPolyfillSupport;
B?.(S2, k), (t2.litHtmlVersions ??= []).push("3.3.3");
var D = (t6, i7, s5) => {
  const e6 = s5?.renderBefore ?? i7;
  let h4 = e6._$litPart$;
  if (void 0 === h4) {
    const t7 = s5?.renderBefore ?? null;
    e6._$litPart$ = h4 = new k(i7.insertBefore(c3(), t7), t7, void 0, s5 ?? {});
  }
  return h4._$AI(t6), h4;
};

// node_modules/lit-element/lit-element.js
var s3 = globalThis;
var i4 = class extends y {
  constructor() {
    super(...arguments), this.renderOptions = { host: this }, this._$Do = void 0;
  }
  createRenderRoot() {
    const t6 = super.createRenderRoot();
    return this.renderOptions.renderBefore ??= t6.firstChild, t6;
  }
  update(t6) {
    const r8 = this.render();
    this.hasUpdated || (this.renderOptions.isConnected = this.isConnected), super.update(t6), this._$Do = D(r8, this.renderRoot, this.renderOptions);
  }
  connectedCallback() {
    super.connectedCallback(), this._$Do?.setConnected(true);
  }
  disconnectedCallback() {
    super.disconnectedCallback(), this._$Do?.setConnected(false);
  }
  render() {
    return E;
  }
};
i4._$litElement$ = true, i4["finalized"] = true, s3.litElementHydrateSupport?.({ LitElement: i4 });
var o4 = s3.litElementPolyfillSupport;
o4?.({ LitElement: i4 });
(s3.litElementVersions ??= []).push("4.2.2");

// node_modules/@lit/reactive-element/decorators/custom-element.js
var t3 = (t6) => (e6, o7) => {
  void 0 !== o7 ? o7.addInitializer(() => {
    customElements.define(t6, e6);
  }) : customElements.define(t6, e6);
};

// node_modules/@lit/reactive-element/decorators/property.js
var o5 = { attribute: true, type: String, converter: u, reflect: false, hasChanged: f };
var r4 = (t6 = o5, e6, r8) => {
  const { kind: n6, metadata: i7 } = r8;
  let s5 = globalThis.litPropertyMetadata.get(i7);
  if (void 0 === s5 && globalThis.litPropertyMetadata.set(i7, s5 = /* @__PURE__ */ new Map()), "setter" === n6 && ((t6 = Object.create(t6)).wrapped = true), s5.set(r8.name, t6), "accessor" === n6) {
    const { name: o7 } = r8;
    return { set(r9) {
      const n7 = e6.get.call(this);
      e6.set.call(this, r9), this.requestUpdate(o7, n7, t6, true, r9);
    }, init(e7) {
      return void 0 !== e7 && this.C(o7, void 0, t6, e7), e7;
    } };
  }
  if ("setter" === n6) {
    const { name: o7 } = r8;
    return function(r9) {
      const n7 = this[o7];
      e6.call(this, r9), this.requestUpdate(o7, n7, t6, true, r9);
    };
  }
  throw Error("Unsupported decorator location: " + n6);
};
function n4(t6) {
  return (e6, o7) => "object" == typeof o7 ? r4(t6, e6, o7) : ((t7, e7, o8) => {
    const r8 = e7.hasOwnProperty(o8);
    return e7.constructor.createProperty(o8, t7), r8 ? Object.getOwnPropertyDescriptor(e7, o8) : void 0;
  })(t6, e6, o7);
}

// node_modules/@lit/reactive-element/decorators/state.js
function r5(r8) {
  return n4({ ...r8, state: true, attribute: false });
}

// node_modules/lit-html/directive-helpers.js
var { I: t4 } = j;
var r6 = (o7) => void 0 === o7.strings;
var m2 = {};
var p3 = (o7, t6 = m2) => o7._$AH = t6;

// node_modules/lit-html/directive.js
var t5 = { ATTRIBUTE: 1, CHILD: 2, PROPERTY: 3, BOOLEAN_ATTRIBUTE: 4, EVENT: 5, ELEMENT: 6 };
var e5 = (t6) => (...e6) => ({ _$litDirective$: t6, values: e6 });
var i5 = class {
  constructor(t6) {
  }
  get _$AU() {
    return this._$AM._$AU;
  }
  _$AT(t6, e6, i7) {
    this._$Ct = t6, this._$AM = e6, this._$Ci = i7;
  }
  _$AS(t6, e6) {
    return this.update(t6, e6);
  }
  update(t6, e6) {
    return this.render(...e6);
  }
};

// node_modules/lit-html/async-directive.js
var s4 = (i7, t6) => {
  const e6 = i7._$AN;
  if (void 0 === e6) return false;
  for (const i8 of e6) i8._$AO?.(t6, false), s4(i8, t6);
  return true;
};
var o6 = (i7) => {
  let t6, e6;
  do {
    if (void 0 === (t6 = i7._$AM)) break;
    e6 = t6._$AN, e6.delete(i7), i7 = t6;
  } while (0 === e6?.size);
};
var r7 = (i7) => {
  for (let t6; t6 = i7._$AM; i7 = t6) {
    let e6 = t6._$AN;
    if (void 0 === e6) t6._$AN = e6 = /* @__PURE__ */ new Set();
    else if (e6.has(i7)) break;
    e6.add(i7), c4(t6);
  }
};
function h3(i7) {
  void 0 !== this._$AN ? (o6(this), this._$AM = i7, r7(this)) : this._$AM = i7;
}
function n5(i7, t6 = false, e6 = 0) {
  const r8 = this._$AH, h4 = this._$AN;
  if (void 0 !== h4 && 0 !== h4.size) if (t6) if (Array.isArray(r8)) for (let i8 = e6; i8 < r8.length; i8++) s4(r8[i8], false), o6(r8[i8]);
  else null != r8 && (s4(r8, false), o6(r8));
  else s4(this, i7);
}
var c4 = (i7) => {
  i7.type == t5.CHILD && (i7._$AP ??= n5, i7._$AQ ??= h3);
};
var f3 = class extends i5 {
  constructor() {
    super(...arguments), this._$AN = void 0;
  }
  _$AT(i7, t6, e6) {
    super._$AT(i7, t6, e6), r7(this), this.isConnected = i7._$AU;
  }
  _$AO(i7, t6 = true) {
    i7 !== this.isConnected && (this.isConnected = i7, i7 ? this.reconnected?.() : this.disconnected?.()), t6 && (s4(this, i7), o6(this));
  }
  setValue(t6) {
    if (r6(this._$Ct)) this._$Ct._$AI(t6, this);
    else {
      const i7 = [...this._$Ct._$AH];
      i7[this._$Ci] = t6, this._$Ct._$AI(i7, this, 0);
    }
  }
  disconnected() {
  }
  reconnected() {
  }
};

// node_modules/lit-html/directives/keyed.js
var i6 = e5(class extends i5 {
  constructor() {
    super(...arguments), this.key = A;
  }
  render(r8, t6) {
    return this.key = r8, t6;
  }
  update(r8, [t6, e6]) {
    return t6 !== this.key && (p3(r8), this.key = t6), e6;
  }
});

// frontend/src/panel.ts
var AuthenticatedMediaDirective = class extends f3 {
  constructor() {
    super(...arguments);
    this.requestUrl = "";
    this.objectUrl = "";
  }
  render(_hass, _url, _rotation = 0) {
    return A;
  }
  async rotateImage(blob, degrees) {
    const image = await createImageBitmap(blob);
    const radians = degrees % 360 * Math.PI / 180;
    const width = Math.ceil(Math.abs(image.width * Math.cos(radians)) + Math.abs(image.height * Math.sin(radians)));
    const height = Math.ceil(Math.abs(image.width * Math.sin(radians)) + Math.abs(image.height * Math.cos(radians)));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) {
      image.close();
      throw new Error("Canvas is unavailable");
    }
    context.translate(width / 2, height / 2);
    context.rotate(radians);
    context.drawImage(image, -image.width / 2, -image.height / 2);
    image.close();
    return await new Promise((resolve, reject) => canvas.toBlob((result) => result ? resolve(result) : reject(new Error("Unable to rotate preview")), "image/jpeg", 0.94));
  }
  update(part, [hass, url, rotation = 0]) {
    const element = part.element;
    if (!url) return A;
    const requestUrl = `${url}|rotation=${element.tagName === "IMG" ? rotation : 0}`;
    if (requestUrl === this.requestUrl) return A;
    this.controller?.abort();
    this.requestUrl = requestUrl;
    const token = hass?.auth?.data?.access_token;
    if (!token) {
      element.src = url;
      return A;
    }
    this.controller = new AbortController();
    void fetch(url, { headers: { Authorization: `Bearer ${token}` }, signal: this.controller.signal }).then((response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.blob();
    }).then(async (blob) => {
      if (this.requestUrl !== requestUrl) return;
      const displayBlob = element.tagName === "IMG" && rotation % 360 !== 0 ? await this.rotateImage(blob, rotation) : blob;
      if (this.requestUrl !== requestUrl) return;
      if (this.objectUrl) URL.revokeObjectURL(this.objectUrl);
      this.objectUrl = URL.createObjectURL(displayBlob);
      element.src = this.objectUrl;
    }).catch((error) => {
      if (this.requestUrl !== requestUrl) return;
      element.removeAttribute("src");
      element.title = `Unable to load authenticated media: ${String(error)}`;
    });
    return A;
  }
  disconnected() {
    this.controller?.abort();
    this.controller = void 0;
    if (this.objectUrl) URL.revokeObjectURL(this.objectUrl);
    this.objectUrl = "";
    this.requestUrl = "";
  }
};
var authenticatedMedia = e5(AuthenticatedMediaDirective);
var FermentationPanel = class extends i4 {
  constructor() {
    super(...arguments);
    this.entries = [];
    this.sessions = [];
    this.logs = [];
    this.logPage = 0;
    this.logTotal = 0;
    this.logErrors = 0;
    this.logWarnings = 0;
    this.selected = "";
    this.activeTab = "session";
    this.frameMode = "original";
    this.growthEnabled = true;
    this.growthMethod = "compare";
    this.growthVersion = "";
    this.growthVersions = [];
    this.growthBusy = false;
    this.sessionId = "";
    this.frameIndex = 0;
    this.frameOffset = 0;
    this.framePage = [];
    this.timeline = [];
    this.image = "";
    this.liveUrl = "";
    this.compareIndex = -1;
    this.compareSessionId = "";
    this.comparisonTimeline = [];
    this.playing = false;
    this.speed = 1;
    this.zoom = 1;
    this.filter = "";
    this.fromDate = "";
    this.toDate = "";
    this.busy = false;
    this.error = "";
    this.diagnosticUrl = "";
    this.diagnosticIncludeMedia = false;
    this.logsPaused = false;
    this.logLevel = "";
    this.logResult = "";
    this.logQuery = "";
    this.logSessionId = "";
    this.logOperationId = "";
    this.logComponent = "";
    this.logStart = "";
    this.logEnd = "";
    this.autoScroll = true;
    this.probeResult = null;
    this.newSessionName = "";
    this.now = Date.now();
    this.videoResolution = "original";
    this.videoQuality = 23;
    this.videoOverlayDate = false;
    this.videoOverlayElapsed = false;
    this.videoOverlayTemperature = false;
    this.videoOverlayHumidity = false;
    this.videoOverlayPosition = "bottom_left";
    this.videoOverlaySize = 24;
    this.videoOverlayColor = "#ffffff";
    this.rotationDegrees = 0;
    this.previewBusy = false;
    this.previewMessage = "";
    this.previewVisible = false;
    this.loading = false;
    this.loadAgain = false;
    this.key = (e6) => {
      if (e6.target?.tagName === "INPUT") return;
      if (e6.key === "ArrowRight") void this.selectFrame(this.frameIndex + 1);
      if (e6.key === "ArrowLeft") void this.selectFrame(this.frameIndex - 1);
      if (e6.key === " ") {
        e6.preventDefault();
        this.togglePlayback();
      }
    };
  }
  connectedCallback() {
    super.connectedCallback();
    void this.subscribeAnalysisUpdates();
    void this.load();
    this.addEventListener("keydown", this.key);
    this.poller = window.setInterval(() => void this.load(), 15e3);
    this.clock = window.setInterval(() => this.now = Date.now(), 1e3);
  }
  disconnectedCallback() {
    super.disconnectedCallback();
    this.analysisUnsubscribe?.();
    this.analysisUnsubscribe = void 0;
    this.analysisConnection = void 0;
    this.removeEventListener("keydown", this.key);
    if (this.poller) window.clearInterval(this.poller);
    if (this.clock) window.clearInterval(this.clock);
    this.stopPlayback();
  }
  updated(changed) {
    if (changed.has("hass")) void this.subscribeAnalysisUpdates();
  }
  async subscribeAnalysisUpdates() {
    const connection = this.hass?.connection;
    if (!connection?.subscribeEvents || connection === this.analysisConnection) return;
    this.analysisUnsubscribe?.();
    this.analysisConnection = connection;
    try {
      this.analysisUnsubscribe = await connection.subscribeEvents((event) => {
        const data = event?.data;
        if (data?.entry_id === this.selected && data?.session_id === this.sessionId) void this.load();
      }, "fermentation_timelapse_analysis_updated");
    } catch (err) {
      this.error = `Analysis event subscription failed: ${String(err)}`;
    }
  }
  async load() {
    if (this.loading) {
      this.loadAgain = true;
      return;
    }
    this.loading = true;
    try {
      const previousSessionId = this.sessionId;
      const previousFrameCount = this.frameCount;
      const wasFollowingLatest = previousFrameCount > 0 && this.frameIndex >= previousFrameCount - 1;
      const result = await this.hass.callWS({ type: "fermentation_timelapse/list" });
      this.entries = result.entries;
      if (!this.entries.some((entry) => entry.id === this.selected)) {
        this.selected = this.entries[0]?.id || "";
        this.sessionId = "";
        this.image = "";
      }
      const video = this.current?.video_defaults;
      if (video) {
        this.videoResolution = video.resolution;
        this.videoQuality = video.quality;
        this.videoOverlayDate = video.overlay_date;
        this.videoOverlayElapsed = video.overlay_elapsed;
        this.videoOverlayTemperature = video.overlay_temperature;
        this.videoOverlayHumidity = video.overlay_humidity;
        this.videoOverlayPosition = video.overlay_position;
        this.videoOverlaySize = video.overlay_size;
        this.videoOverlayColor = video.overlay_color;
        this.rotationDegrees = video.rotation_degrees || 0;
      }
      if (this.selected) {
        const [history, logPage] = await Promise.all([
          this.hass.callWS({ type: "fermentation_timelapse/sessions", entry_id: this.selected }),
          this.logsPaused ? Promise.resolve({ records: this.logs, total: this.logTotal, errors: this.logErrors, warnings: this.logWarnings }) : this.hass.callWS({ type: "fermentation_timelapse/logs", entry_id: this.selected, page: this.logPage, page_size: 100, level: this.logLevel || void 0, result: this.logResult || void 0, query: this.logQuery || void 0, session_id: this.logSessionId || void 0, operation_id: this.logOperationId || void 0, component: this.logComponent || void 0, start: this.logStart ? new Date(this.logStart).toISOString() : void 0, end: this.logEnd ? new Date(this.logEnd).toISOString() : void 0 })
        ]);
        this.sessions = history.sessions;
        this.logs = logPage.records;
        this.logTotal = logPage.total || 0;
        this.logErrors = logPage.errors || 0;
        this.logWarnings = logPage.warnings || 0;
        await this.updateComplete;
        if (this.autoScroll) {
          const container = this.shadowRoot?.querySelector(".log-list");
          if (container) container.scrollTop = 0;
        }
        const activeSessionId = this.current?.active ? this.current.session?.id : void 0;
        if (activeSessionId && this.sessionId !== activeSessionId) this.sessionId = activeSessionId;
        else if (!this.sessionId) this.sessionId = this.sessions[0]?.id || "";
        if (this.current?.active && this.current.session) this.growthEnabled = this.current.session.measure_growth !== false;
        const sessionChanged = previousSessionId !== this.sessionId;
        const frameCount = this.frameCount;
        const targetFrame = frameCount ? sessionChanged || wasFollowingLatest ? frameCount - 1 : Math.min(this.frameIndex, frameCount - 1) : 0;
        this.frameIndex = targetFrame;
        const requestedPage = Math.floor(targetFrame / 100);
        await Promise.all([this.loadFramePage(requestedPage), this.loadTimeline()]);
        if (frameCount) await this.selectFrame(targetFrame);
        else this.image = "";
        await this.loadGrowth();
      }
    } catch (err) {
      this.error = String(err);
    } finally {
      this.loading = false;
      if (this.loadAgain) {
        this.loadAgain = false;
        void this.load();
      }
    }
  }
  async act(service, data = {}) {
    this.busy = true;
    this.error = "";
    try {
      await this.hass.callWS({ type: "fermentation_timelapse/action", entry_id: this.selected, action: service, data });
      await this.load();
    } catch (err) {
      this.error = String(err);
    } finally {
      this.busy = false;
    }
  }
  async takePreview() {
    this.previewBusy = true;
    this.previewMessage = this.t("captureWorking");
    this.error = "";
    try {
      await this.hass.callWS({ type: "fermentation_timelapse/capture_preview", entry_id: this.selected });
      await this.load();
      this.previewVisible = true;
      this.previewMessage = this.t("previewReady");
    } catch (err) {
      this.previewMessage = "";
      this.error = String(err);
    } finally {
      this.previewBusy = false;
    }
  }
  async downloadMedia(url, filename) {
    try {
      const token = this.hass?.auth?.data?.access_token;
      const response = await fetch(url, token ? { headers: { Authorization: `Bearer ${token}` } } : {});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const objectUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1e3);
    } catch (err) {
      this.error = `Download failed: ${String(err)}`;
    }
  }
  async ws(type, values = {}) {
    try {
      await this.hass.callWS({ type: `fermentation_timelapse/${type}`, entry_id: this.selected, ...values });
      await this.load();
    } catch (err) {
      this.error = String(err);
    }
  }
  async setVideoPreference(key, value) {
    await this.ws("set_setting", { key, value });
  }
  async loadGrowth(version) {
    if (!this.selected || !this.sessionId) {
      this.growthData = void 0;
      this.growthVersions = [];
      return;
    }
    try {
      const response = await this.hass.callWS({ type: "fermentation_timelapse/growth_analysis", entry_id: this.selected, session_id: this.sessionId, action: "status", version: version || this.growthVersion || void 0 });
      this.growthVersions = response.versions || [];
      this.growthData = response.analysis || void 0;
      this.growthVersion = response.selected_version || "";
    } catch (err) {
      this.error = String(err);
    }
  }
  async processGrowth() {
    if (!this.sessionId || this.growthBusy) return;
    this.growthBusy = true;
    try {
      const response = await this.hass.callWS({ type: "fermentation_timelapse/growth_analysis", entry_id: this.selected, session_id: this.sessionId, action: "process" });
      this.growthVersion = response.analysis_version || this.growthVersion;
      await this.loadGrowth(this.growthVersion);
    } catch (err) {
      this.error = String(err);
    } finally {
      this.growthBusy = false;
    }
  }
  async setGrowthEnabled(enabled) {
    this.growthEnabled = enabled;
    if (!this.current?.active) return;
    await this.act("set_growth_enabled", { enabled });
    await this.loadGrowth();
  }
  growthMethodName(method) {
    return this.t(method === "brightness_threshold" ? "growthThreshold" : method === "brightness_edge" ? "growthEdge" : "growthBrightPixels");
  }
  growthChart() {
    const methods = this.growthMethod === "compare" ? ["brightness_threshold", "brightness_edge", "bright_pixels"] : [this.growthMethod];
    const data = this.growthData?.frames || [];
    const values = methods.flatMap((method) => data.map((row) => Number(row.methods[method]?.factor)).filter((value) => Number.isFinite(value)));
    if (!data.length) return b2`<p>${this.t("growthNoFrames")}</p>`;
    if (!values.length) return b2`<p>${this.t("growthNoReliable")}</p>`;
    const max = Math.max(...values, 1), low = 1, high = max + Math.max(0.1, max - 1) * 0.12;
    const duration = Math.max(1, ...data.map((row) => row.elapsed_seconds || 0));
    const x2 = (row) => 6.25 + (row.elapsed_seconds || 0) / duration * 90;
    const y3 = (value) => 5 + (high - Math.max(low, value)) / (high - low) * 90;
    const colors = { brightness_threshold: "#f0ad32", brightness_edge: "#38a6d7", bright_pixels: "#55bf72" };
    return b2`<div class="growth-chart"><div class="growth-legend">${methods.map((method) => b2`<span><i style="background:${colors[method]}"></i>${this.growthMethodName(method)}</span>`)}</div><div class="growth-plot-row"><div class="growth-y-labels">${[0, 1, 2, 3].map((tick) => b2`<span>x${(high - (high - low) * tick / 3).toFixed(2)}</span>`)}</div><div class="growth-plot" role="img" aria-label=${this.t("growthChart")}>
      ${methods.map((method) => {
      const segments = [];
      let segment = [];
      const validRows = data.filter((row) => row.methods[method]?.reliable && row.methods[method]?.factor != null && Number.isFinite(Number(row.methods[method]?.factor)));
      for (const row of data) {
        if (validRows.includes(row)) {
          segment.push(row);
        } else if (segment.length) {
          segments.push(segment);
          segment = [];
        }
      }
      if (segment.length) segments.push(segment);
      const lines = segments.flatMap((part) => part.slice(1).map((row, index) => {
        const previous = part[index], x1 = x2(previous), y1 = y3(Number(previous.methods[method].factor)), x22 = x2(row), y22 = y3(Number(row.methods[method].factor)), dx = x22 - x1, dy = (y22 - y1) * 0.275;
        return { left: x1, top: y1, width: Math.hypot(dx, dy), angle: Math.atan2(dy, dx) * 180 / Math.PI };
      }));
      return b2`${lines.map((line) => b2`<span class="growth-line" style="left:${line.left}%;top:${line.top}%;width:${line.width}%;transform:rotate(${line.angle}deg);background:${colors[method]}"></span>`)}${validRows.map((row) => {
        const factor = Number(row.methods[method].factor);
        return b2`<button class="growth-point" title="${row.time} · x${factor.toFixed(4)}" aria-label="${this.growthMethodName(method)} ${row.time} x${factor.toFixed(2)}" style="left:${x2(row)}%;top:${y3(factor)}%;background:${colors[method]}" @click=${() => this.selectFrame(row.frame_id - 1)}></button>`;
      })}`;
    })}</div></div><div class="growth-x-labels"><span>0</span><span>${Math.round(duration / 60)} ${this.t("minutes")}</span></div></div>`;
  }
  growthView() {
    const sessionId = this.sessionId, version = this.growthData?.analysis_version || this.growthVersion;
    const selectedRow = this.growthData?.frames.find((row) => row.frame_id === this.selectedFrame?.id) || this.growthData?.frames.at(-1);
    const methods = this.growthMethod === "compare" ? ["brightness_threshold", "brightness_edge", "bright_pixels"] : [this.growthMethod];
    const progress = this.growthData?.total_frames ? Math.round(this.growthData.processed_frames / this.growthData.total_frames * 100) : 0;
    return b2`<div class="growth-view"><div class="toolbar"><label>${this.t("growthMethod")} <select .value=${this.growthMethod} @change=${(e6) => this.growthMethod = e6.target.value}><option value="compare">${this.t("growthCompare")}</option><option value="brightness_threshold">${this.t("growthThreshold")}</option><option value="brightness_edge">${this.t("growthEdge")}</option><option value="bright_pixels">${this.t("growthBrightPixels")}</option></select></label>
      ${this.growthVersions.length > 1 ? b2`<label>${this.t("growthVersion")} <select .value=${this.growthVersion} @change=${(e6) => {
      this.growthVersion = e6.target.value;
      void this.loadGrowth(this.growthVersion);
    }}>${this.growthVersions.map((item) => b2`<option value=${item.analysis_version}>${item.analysis_version} · ${item.status}</option>`)}</select></label>` : ""}
      <button ?disabled=${!sessionId || this.growthBusy || this.growthData?.status === "running"} @click=${() => this.processGrowth()}>${this.growthBusy || this.growthData?.status === "running" ? this.t("growthProcessing") : this.t("growthReprocess")}</button></div>
      <small>${this.growthData ? `${version} \xB7 ${this.growthData.status} \xB7 ${this.growthData.processed_frames}/${this.growthData.total_frames} (${progress}%)` : this.t("growthNotRun")}</small>
      ${this.growthChart()}
      <div class="grid">${methods.map((method) => {
      const measurement = selectedRow?.methods[method];
      const reference = this.growthData?.reference_frames?.[method];
      const annotation = measurement?.annotated_file;
      const annotationUrl = annotation && version ? `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(sessionId)}/analysis/${encodeURIComponent(version)}/${method}/${encodeURIComponent(annotation)}` : "";
      return b2`<section class="growth-result"><h3>${this.growthMethodName(method)}</h3><p>${measurement?.reliable && measurement.factor != null ? `x${measurement.factor.toFixed(2)}` : this.t("growthUnreliable")}</p><p>${this.t("growthConfidence")}: ${measurement?.confidence?.toFixed(2) ?? "\u2014"} · ${this.t("growthReference")}: ${reference?.frame_id ?? "\u2014"}</p><small>${measurement?.reason || ""}</small>${annotationUrl ? b2`<img ${authenticatedMedia(this.hass, annotationUrl)} alt="${this.growthMethodName(method)} · ${this.t("selectedImage")}">` : ""}</section>`;
    })}</div>
      ${this.growthMethod === "bright_pixels" ? b2`<p>${this.t("growthPixelsHelp")}</p>` : ""}
    </div>`;
  }
  async exportDiagnostics() {
    try {
      const result = await this.hass.callWS({ type: "fermentation_timelapse/export_diagnostics", entry_id: this.selected, session_id: this.sessionId || void 0, include_media: this.diagnosticIncludeMedia });
      this.diagnosticUrl = result.url;
    } catch (err) {
      this.error = String(err);
    }
  }
  async exportLogs() {
    try {
      const result = await this.hass.callWS({ type: "fermentation_timelapse/export_logs", entry_id: this.selected, level: this.logLevel || void 0, result: this.logResult || void 0, query: this.logQuery || void 0, session_id: this.logSessionId || void 0, operation_id: this.logOperationId || void 0, component: this.logComponent || void 0, start: this.logStart ? new Date(this.logStart).toISOString() : void 0, end: this.logEnd ? new Date(this.logEnd).toISOString() : void 0 });
      this.diagnosticUrl = result.url;
    } catch (err) {
      this.error = String(err);
    }
  }
  openSessionLogs(sessionId, component, operationId) {
    this.activeTab = "logs";
    this.logSessionId = sessionId;
    this.logComponent = component || "";
    this.logOperationId = operationId || "";
    this.logPage = 0;
    void this.load();
    window.setTimeout(() => this.shadowRoot?.querySelector("#log-section")?.scrollIntoView({ behavior: "smooth" }), 0);
  }
  async toggleLive() {
    if (this.liveUrl) {
      this.liveUrl = "";
      return;
    }
    try {
      const result = await this.hass.callWS({ type: "camera/stream", entity_id: this.current?.camera, format: "hls" });
      this.liveUrl = result.url;
    } catch (err) {
      this.error = `${this.t("liveError")}: ${String(err)}`;
    }
  }
  async runProbe(probe) {
    this.probeResult = null;
    try {
      this.probeResult = await this.hass.callWS({ type: "fermentation_timelapse/diagnostic_probe", entry_id: this.selected, probe, session_id: this.sessionId || void 0 });
    } catch (err) {
      this.probeResult = { ok: false, error: String(err) };
    }
  }
  get current() {
    return this.entries.find((entry) => entry.id === this.selected);
  }
  get chosen() {
    return this.sessions.find((session) => session.id === this.sessionId) || this.current?.session;
  }
  get frames() {
    return this.framePage;
  }
  get frameCount() {
    return this.chosen?.frame_count || 0;
  }
  get selectedFrame() {
    return this.frames[this.frameIndex - this.frameOffset];
  }
  async loadFramePage(page) {
    if (!this.sessionId) {
      this.framePage = [];
      this.frameOffset = 0;
      return;
    }
    const result = await this.hass.callWS({ type: "fermentation_timelapse/frames", entry_id: this.selected, session_id: this.sessionId, page, page_size: 100 });
    this.framePage = result.frames;
    this.frameOffset = result.offset;
  }
  async loadTimeline() {
    if (!this.sessionId) {
      this.timeline = [];
      return;
    }
    const result = await this.hass.callWS({ type: "fermentation_timelapse/timeline", entry_id: this.selected, session_id: this.sessionId, max_points: 1500 });
    this.timeline = result.points || [];
  }
  async loadComparisonTimeline() {
    if (!this.compareSessionId) {
      this.comparisonTimeline = [];
      return;
    }
    try {
      const result = await this.hass.callWS({ type: "fermentation_timelapse/timeline", entry_id: this.selected, session_id: this.compareSessionId, max_points: 1500 });
      this.comparisonTimeline = result.points || [];
    } catch (err) {
      this.error = String(err);
    }
  }
  async loadComparisonFrames() {
    if (!this.frameCount) {
      this.firstFrame = void 0;
      this.lastFrame = void 0;
      return;
    }
    const lastPage = Math.floor((this.frameCount - 1) / 100);
    const [first, last] = await Promise.all([
      this.hass.callWS({ type: "fermentation_timelapse/frames", entry_id: this.selected, session_id: this.sessionId, page: 0, page_size: 100 }),
      this.hass.callWS({ type: "fermentation_timelapse/frames", entry_id: this.selected, session_id: this.sessionId, page: lastPage, page_size: 100 })
    ]);
    this.firstFrame = first.frames[0];
    this.lastFrame = last.frames.at(-1);
  }
  get visibleSessions() {
    const term = this.filter.toLocaleLowerCase();
    return this.sessions.filter((session) => (!term || `${session.name} ${session.notes || ""} ${session.started}`.toLocaleLowerCase().includes(term)) && (!this.fromDate || session.started.slice(0, 10) >= this.fromDate) && (!this.toDate || session.started.slice(0, 10) <= this.toDate));
  }
  async selectFrame(index) {
    this.frameIndex = Math.max(0, Math.min(this.frameCount - 1, index));
    const page = Math.floor(this.frameIndex / 100);
    if (page * 100 !== this.frameOffset) await this.loadFramePage(page);
    const frame = this.frames[this.frameIndex - this.frameOffset];
    if (!frame) return;
    this.sessionId = this.chosen?.id || this.sessionId;
    this.image = `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(this.sessionId)}/${encodeURIComponent(frame.file)}?v=${frame.id}`;
  }
  async selectSession(sessionId) {
    this.activeTab = "frames";
    this.frameMode = "original";
    this.sessionId = sessionId;
    const count = this.sessions.find((session) => session.id === sessionId)?.frame_count || 0;
    this.frameIndex = Math.max(0, count - 1);
    await Promise.all([this.loadFramePage(Math.floor(this.frameIndex / 100)), this.loadTimeline()]);
    await this.loadGrowth();
    if (count) await this.selectFrame(this.frameIndex);
    else this.image = "";
  }
  async selectNearestFrame(value) {
    const target = new Date(value).getTime();
    if (!Number.isFinite(target) || !this.timeline.length) return;
    const nearest = this.timeline.reduce((best, point) => Math.abs(new Date(point.time).getTime() - target) < Math.abs(new Date(best.time).getTime() - target) ? point : best);
    await this.selectFrame(nearest.index);
  }
  async copyText(value) {
    try {
      await navigator.clipboard.writeText(value);
    } catch (err) {
      this.error = `Clipboard unavailable: ${String(err)}`;
    }
  }
  sensorKeys() {
    return [.../* @__PURE__ */ new Set([
      "temperature",
      "humidity",
      "battery",
      "wifi",
      ...this.timeline.flatMap((point) => Object.keys(point.sensors || {})),
      ...this.comparisonTimeline.flatMap((point) => Object.keys(point.sensors || {}))
    ])];
  }
  sensorChart(key) {
    const points = this.timeline.map((point) => ({ index: point.index, value: Number(point.sensors?.[key]?.value), time: point.time })).filter((point) => Number.isFinite(point.value));
    if (points.length < 2) return b2`<p>${this.t("noReadings")} ${key}.</p>`;
    const values = points.map((point) => point.value), low = Math.min(...values), high = Math.max(...values), spread = high - low || 1;
    const x2 = (index) => 20 + index * 760 / Math.max(1, this.frameCount - 1);
    const y3 = (value) => 180 - (value - low) / spread * 150;
    const coords = points.map((point) => `${x2(point.index)},${y3(point.value)}`).join(" ");
    return b2`<svg viewBox="0 0 800 200" role="img" aria-label="${key} over time" style="width:100%;height:auto"><polyline points=${coords} fill="none" stroke="var(--primary-color)" stroke-width="3"></polyline>${points.map((point) => b2`<circle cx=${x2(point.index)} cy=${y3(point.value)} r="4" fill="var(--primary-color)" role="button" tabindex="0" aria-label="${key}: ${this.formatSensorValue(key, point.value)}" @click=${() => this.selectFrame(point.index)} @keydown=${(e6) => {
      if (e6.key === "Enter") void this.selectFrame(point.index);
    }}><title>${point.time}: ${this.formatSensorValue(key, point.value)}</title></circle>`)}</svg><small>${this.formatSensorValue(key, low)} — ${this.formatSensorValue(key, high)}</small>`;
  }
  compareSensorChart(key) {
    const session = this.sessions.find((item) => item.id === this.compareSessionId);
    const first = this.timeline.map((point) => ({ ...point, value: Number(point.sensors?.[key]?.value) })).filter((point) => Number.isFinite(point.value));
    const second = this.comparisonTimeline.map((point) => ({ ...point, value: Number(point.sensors?.[key]?.value) })).filter((point) => Number.isFinite(point.value));
    const values = [...first, ...second].map((point) => point.value);
    if (first.length < 2 || second.length < 2) return b2`<p>${this.t("bothReadings")} ${key}.</p>`;
    const low = Math.min(...values), high = Math.max(...values), spread = high - low || 1;
    const coords = (points, count) => points.map((point) => `${20 + point.index / Math.max(1, count - 1) * 760},${180 - (point.value - low) / spread * 150}`).join(" ");
    return b2`<p>${this.chosen?.name || this.chosen?.started} (blue) · ${session?.name || session?.started} (orange)</p><svg viewBox="0 0 800 200" role="img" aria-label="Compare ${key}" style="width:100%;height:auto"><polyline points=${coords(first, this.frameCount)} fill="none" stroke="var(--primary-color)" stroke-width="3"></polyline><polyline points=${coords(second, session?.frame_count || 0)} fill="none" stroke="var(--warning-color)" stroke-width="3"></polyline></svg><small>${this.formatSensorValue(key, low)} — ${this.formatSensorValue(key, high)}</small>`;
  }
  setComparisonFrame(slot) {
    const frame = this.selectedFrame;
    if (!frame) return;
    const value = { sessionId: this.sessionId, frame };
    if (slot === "A") this.compareFrameA = value;
    else this.compareFrameB = value;
  }
  sessionStats(session) {
    const stats = session.temperature_statistics;
    if (!stats) return this.t("temperatureStatsUnavailable");
    return `${this.t("temperatureAverage")} ${stats.average.toFixed(1)}\xB0 \xB7 ${this.t("temperatureMinimum")} ${stats.minimum.toFixed(1)}\xB0 \xB7 ${this.t("temperatureMaximum")} ${stats.maximum.toFixed(1)}\xB0`;
  }
  formatSensorValue(key, value) {
    if (key !== "temperature" || value == null || value === "") return String(value ?? "\u2014");
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(1) : String(value);
  }
  formatFrameSensors(sensors) {
    if (!sensors) return "";
    return JSON.stringify(Object.fromEntries(Object.entries(sensors).map(([key, sensor]) => [
      key,
      key === "temperature" ? { ...sensor, value: this.formatSensorValue(key, sensor.value) } : sensor
    ])));
  }
  formatBytes(value) {
    return value == null ? "\u2014" : new Intl.NumberFormat(void 0, { style: "unit", unit: "byte", unitDisplay: "narrow", notation: "compact" }).format(value);
  }
  countdown(value) {
    if (!value) return "\u2014";
    const seconds = Math.max(0, Math.ceil((new Date(value).getTime() - this.now) / 1e3));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  }
  startPlayback() {
    this.stopPlayback();
    this.playing = true;
    this.player = window.setInterval(() => {
      if (this.frameIndex + 1 >= this.frameCount) {
        void this.selectFrame(0);
      } else {
        void this.selectFrame(this.frameIndex + 1);
      }
    }, 1e3 / this.speed);
  }
  stopPlayback() {
    this.playing = false;
    if (this.player) window.clearInterval(this.player);
    this.player = void 0;
  }
  togglePlayback() {
    this.playing ? this.stopPlayback() : this.startPlayback();
  }
  async editSession(session) {
    const name = window.prompt(this.t("editNamePrompt"), session.name || "");
    if (name === null) return;
    const notes = window.prompt(this.t("editNotesPrompt"), session.notes || "");
    if (notes === null) return;
    await this.ws("update_session", { session_id: session.id, name, notes });
  }
  async startSession() {
    await this.act("start", { name: this.newSessionName.trim(), measure_growth: this.growthEnabled });
    if (!this.error) this.newSessionName = "";
  }
  async deleteSession(session) {
    if (!window.confirm(`${this.t("confirmDelete")} \xAB${session.name || session.started}\xBB?`)) return;
    await this.ws("delete_session", { session_id: session.id });
    if (this.sessionId === session.id) {
      this.sessionId = "";
      this.image = "";
    }
  }
  t(key) {
    const lang = (this.hass?.locale?.language || "en").split("-")[0];
    const words = {
      ca: { title: "Fermentaci\xF3", tabSession: "Sessi\xF3", tabFrames: "Fotogrames", tabHistory: "Hist\xF2ric", tabDiagnostics: "Diagn\xF2stic", tabLogs: "Logs", modeOriginal: "Original", modeVision: "Visi\xF3 artificial", growthMeasure: "Mesurar creixement de la massa en aquesta sessi\xF3", growthMethod: "M\xE8tode de detecci\xF3", growthCompare: "Comparar m\xE8todes", growthThreshold: "Llindar de brillantor", growthEdge: "Vora de brillantor", growthBrightPixels: "P\xEDxels clars", growthVersion: "Versi\xF3 de l\u2019an\xE0lisi", growthProcessing: "Processant sessi\xF3\u2026", growthReprocess: "Processa / reprocessa sessi\xF3", growthNotRun: "Aquesta sessi\xF3 encara no s\u2019ha analitzat", growthNoFrames: "Encara no hi ha fotogrames processats.", growthNoReliable: "Encara no hi ha mesures fiables per mostrar.", growthUnreliable: "No fiable", growthConfidence: "Confian\xE7a", growthReference: "Refer\xE8ncia", growthChart: "Factor d\u2019altura visible al llarg del temps", growthPixelsHelp: "P\xEDxels clars: compta grisos >=155 i detecta la superf\xEDcie quan almenys el 55% de la fila supera aquest llindar.", fermenter: "Fermentadora", current: "Sessi\xF3 actual", status: "Estat", idle: "Aturada", lastCapture: "\xDAltima captura", nextCapture: "Pr\xF2xima captura", temperature: "Temperatura", humidity: "Humitat", session: "sessi\xF3", start: "Inicia", finish: "Finalitza", pause: "Pausa", resume: "Repr\xE8n", capture: "Captura ara", explorer: "Explorador de fotogrames", history: "Hist\xF2ric de sessions", logs: "Logs i diagn\xF2stic", refresh: "Actualitza", frames: "fotogrames", video: "V\xEDdeo", regenerate: "Regenera MP4", previewVideo: "Genera previsualitzaci\xF3", download: "Descarrega", first: "Primera", previous: "Anterior", next: "Seg\xFCent", last: "\xDAltima", selectFrame: "Selecciona un fotograma", play: "Reprodueix", stop: "Atura", compare: "Compara primera/\xFAltima", filter: "Filtra per nom", delete: "Elimina", edit: "Edita nom i notes", live: "V\xEDdeo en directe", stopLive: "Atura v\xEDdeo en directe", clearLogs: "Esborra logs", elapsed: "Temps transcorregut", freeStorage: "Espai lliure", battery: "Bateria", wifi: "Wi-Fi", minutesBetween: "Minuts entre captures", fps: "FPS", dateTime: "Data i hora", captureLogs: "Mostra els logs de captura", timeline: "Gr\xE0fica completa de temperatura i humitat", compareSessions: "Compara dues fermentacions", selectAnother: "Selecciona una altra sessi\xF3", setA: "Desa la comparaci\xF3 A", setB: "Desa la comparaci\xF3 B", zoom: "Zoom", sessionDiagnostic: "Resum de diagn\xF2stic de la sessi\xF3", duration: "Durada", failedCaptures: "Captures fallides", successRate: "Percentatge correcte", captureTime: "Temps mitj\xE0/m\xE0xim de captura", photos: "Fotografies", folder: "Carpeta", videoValidation: "Validaci\xF3 del v\xEDdeo", viewVideoLogs: "Mostra logs de generaci\xF3", viewSessionLogs: "Mostra logs de sessi\xF3", videoOptions: "Opcions de MP4", resolution: "Resoluci\xF3", quality: "Qualitat CRF", textPosition: "Posici\xF3 del text", textSize: "Mida del text", textColor: "Color del text", showDate: "Mostra hora (HH:MM)", showElapsed: "Mostra temps transcorregut", showTemperature: "Mostra temperatura", showHumidity: "Mostra humitat", manualDiagnostics: "Diagn\xF2stic manual", test: "Prova", includeMedia: "Inclou fotos i v\xEDdeos (ZIP gran)", exportLogs: "Exporta els logs filtrats", matchingRecords: "registres coincidents", older: "M\xE9s antics", newer: "M\xE9s recents", allLevels: "Tots els nivells", searchLogs: "Cerca als logs", sessionId: "ID de sessi\xF3", operationId: "ID d\u2019operaci\xF3", component: "Component", from: "Des de", to: "Fins a", pauseUpdates: "Pausa les actualitzacions", resumeUpdates: "Repr\xE8n les actualitzacions", autoscroll: "Despla\xE7ament autom\xE0tic", copy: "Copia", logLevel: "Nivell del log", result: "Resultat", allResults: "Tots els resultats", success: "Correcte", failure: "Fallit", diagnostics: "diagn\xF2stic", export: "exportaci\xF3", on: "activat", off: "desactivat", errors: "errors", warnings: "avisos", noReadings: "No hi ha lectures de", bothReadings: "Calen com a m\xEDnim dues lectures per a", temperatureStatsUnavailable: "Estad\xEDstiques de temperatura no disponibles", temperatureAverage: "Temperatura mitjana", temperatureMinimum: "m\xEDnima", temperatureMaximum: "m\xE0xima", elapsedTime: "Temps transcorregut", latestPhoto: "\xDAltima fotografia", sessionDescription: "Nom o descripci\xF3 de la sessi\xF3", sessionThumbnail: "Miniatura de la sessi\xF3", inProgress: "en curs", editNamePrompt: "Nom de la sessi\xF3", editNotesPrompt: "Notes de la sessi\xF3", confirmDelete: "Vols eliminar definitivament aquesta sessi\xF3 i tots els fitxers?", lastCaptureError: "Error a l\u2019\xFAltima captura", unchangedCapture: "La imatge \xE9s id\xE8ntica a l\u2019anterior; no es pot confirmar que sigui una captura nova. Comprova la vista actual a la integraci\xF3 o a l\u2019app de la c\xE0mera.", liveError: "V\xEDdeo en directe no disponible", copyPath: "Copia la ruta absoluta", startDate: "Inici", endDate: "Finalitzaci\xF3", selectedImage: "Fotografia seleccionada", firstFrame: "Primer fotograma", lastFrame: "\xDAltim fotograma", selectedFrameComparison: "Comparaci\xF3 de fotogrames", passed: "correcte", notGenerated: "no generat", frameCount: "Fotogrames", sensorsCsv: "CSV de sensors", minutes: "minuts", seconds: "s", previewCapture: "Fes una captura de previsualitzaci\xF3 (no es desa)", previewNotSaved: "La imatge nom\xE9s es conserva temporalment fins que HA es reinicia o fas una altra captura", rotation: "Gira la imatge (graus)", working: "Processant\u2026", captureWorking: "Capturant imatge\u2026", previewReady: "Previsualitzaci\xF3 actualitzada", showLatestPreview: "Mostra l\u2019\xFAltima previsualitzaci\xF3", closePreview: "Tanca previsualitzaci\xF3", recoverSession: "Recupera sessi\xF3" },
      es: { title: "Fermentaci\xF3n", tabSession: "Sesi\xF3n", tabFrames: "Fotogramas", tabHistory: "Historial", tabDiagnostics: "Diagn\xF3stico", tabLogs: "Registros", modeOriginal: "Original", modeVision: "Visi\xF3n artificial", growthMeasure: "Medir el crecimiento de la masa en esta sesi\xF3n", growthMethod: "M\xE9todo de detecci\xF3n", growthCompare: "Comparar m\xE9todos", growthThreshold: "Umbral de brillo", growthEdge: "Borde de brillo", growthBrightPixels: "P\xEDxeles claros", growthVersion: "Versi\xF3n del an\xE1lisis", growthProcessing: "Procesando sesi\xF3n\u2026", growthReprocess: "Procesar / reprocesar sesi\xF3n", growthNotRun: "Esta sesi\xF3n todav\xEDa no se ha analizado", growthNoFrames: "Todav\xEDa no hay fotogramas procesados.", growthNoReliable: "Todav\xEDa no hay mediciones fiables.", growthUnreliable: "No fiable", growthConfidence: "Confianza", growthReference: "Referencia", growthChart: "Factor de altura visible a lo largo del tiempo", growthPixelsHelp: "P\xEDxeles claros: cuenta grises >=155 y detecta la superficie cuando al menos el 55% de la fila supera este umbral.", fermenter: "Fermentadora", current: "Sesi\xF3n actual", status: "Estado", idle: "Detenida", lastCapture: "\xDAltima captura", nextCapture: "Pr\xF3xima captura", temperature: "Temperatura", humidity: "Humedad", session: "sesi\xF3n", start: "Iniciar", finish: "Finalizar", pause: "Pausar", resume: "Reanudar", capture: "Capturar ahora", explorer: "Explorador de fotogramas", history: "Historial de sesiones", logs: "Registros y diagn\xF3stico", refresh: "Actualizar", frames: "fotogramas", video: "V\xEDdeo", regenerate: "Regenerar MP4", previewVideo: "Generar previsualizaci\xF3n", download: "Descargar", first: "Primera", previous: "Anterior", next: "Siguiente", last: "\xDAltima", selectFrame: "Seleccionar fotograma", play: "Reproducir", stop: "Detener", compare: "Comparar primera/\xFAltima", filter: "Filtrar por nombre", delete: "Eliminar", edit: "Editar nombre y notas", live: "V\xEDdeo en directo", stopLive: "Detener v\xEDdeo en directo", clearLogs: "Borrar registros", elapsed: "Tiempo transcurrido", freeStorage: "Espacio libre", battery: "Bater\xEDa", wifi: "Wi-Fi", minutesBetween: "Minutos entre capturas", fps: "FPS", dateTime: "Fecha y hora", captureLogs: "Ver registros de captura", timeline: "Gr\xE1fica completa de temperatura y humedad", compareSessions: "Comparar dos fermentaciones", selectAnother: "Seleccionar otra sesi\xF3n", setA: "Guardar comparaci\xF3n A", setB: "Guardar comparaci\xF3n B", zoom: "Zoom", sessionDiagnostic: "Resumen de diagn\xF3stico de la sesi\xF3n", duration: "Duraci\xF3n", failedCaptures: "Capturas fallidas", successRate: "Porcentaje correcto", captureTime: "Tiempo medio/m\xE1ximo de captura", photos: "Fotograf\xEDas", folder: "Carpeta", videoValidation: "Validaci\xF3n del v\xEDdeo", viewVideoLogs: "Ver registros de generaci\xF3n", viewSessionLogs: "Ver registros de sesi\xF3n", videoOptions: "Opciones de MP4", resolution: "Resoluci\xF3n", quality: "Calidad CRF", textPosition: "Posici\xF3n del texto", textSize: "Tama\xF1o del texto", textColor: "Color del texto", showDate: "Mostrar hora (HH:MM)", showElapsed: "Mostrar tiempo transcurrido", showTemperature: "Mostrar temperatura", showHumidity: "Mostrar humedad", manualDiagnostics: "Diagn\xF3stico manual", test: "Prueba", includeMedia: "Incluir fotos y v\xEDdeos (ZIP grande)", exportLogs: "Exportar registros filtrados", matchingRecords: "registros coincidentes", older: "M\xE1s antiguos", newer: "M\xE1s recientes", allLevels: "Todos los niveles", searchLogs: "Buscar registros", sessionId: "ID de sesi\xF3n", operationId: "ID de operaci\xF3n", component: "Componente", from: "Desde", to: "Hasta", pauseUpdates: "Pausar actualizaciones", resumeUpdates: "Reanudar actualizaciones", autoscroll: "Desplazamiento autom\xE1tico", copy: "Copiar", logLevel: "Nivel del registro", result: "Resultado", allResults: "Todos los resultados", success: "Correcto", failure: "Fallido", diagnostics: "diagn\xF3stico", export: "exportaci\xF3n", on: "activado", off: "desactivado", errors: "errores", warnings: "avisos", noReadings: "No hay lecturas de", temperatureStatsUnavailable: "Estad\xEDsticas de temperatura no disponibles", temperatureAverage: "Temperatura media", temperatureMinimum: "m\xEDnima", temperatureMaximum: "m\xE1xima", bothReadings: "Ambas sesiones necesitan al menos dos lecturas de", latestPhoto: "\xDAltima fotograf\xEDa", sessionDescription: "Nombre o descripci\xF3n de la sesi\xF3n", sessionThumbnail: "Miniatura de la sesi\xF3n", inProgress: "en curso", editNamePrompt: "Nombre de la sesi\xF3n", editNotesPrompt: "Notas de la sesi\xF3n", confirmDelete: "\xBFEliminar definitivamente esta sesi\xF3n y todos sus archivos?", lastCaptureError: "Error en la \xFAltima captura", unchangedCapture: "La imagen es id\xE9ntica a la anterior; no se puede confirmar que sea una captura nueva. Comprueba la vista actual en la integraci\xF3n o en la app de la c\xE1mara.", liveError: "V\xEDdeo en directo no disponible", copyPath: "Copiar ruta absoluta", startDate: "Inicio", endDate: "Finalizaci\xF3n", selectedImage: "Fotograf\xEDa seleccionada", firstFrame: "Primer fotograma", lastFrame: "\xDAltimo fotograma", selectedFrameComparison: "Comparaci\xF3n de fotogramas", passed: "correcto", notGenerated: "no generado", frameCount: "Fotogramas", sensorsCsv: "CSV de sensores", minutes: "minutos", seconds: "s", previewCapture: "Hacer una captura de vista previa (no se guarda)", previewNotSaved: "Se conserva temporalmente hasta reiniciar HA o hacer otra vista previa", rotation: "Girar imagen (grados)", working: "Procesando\u2026", captureWorking: "Capturando imagen\u2026", previewReady: "Vista previa actualizada", showLatestPreview: "Mostrar \xFAltima vista previa", closePreview: "Cerrar vista previa", recoverSession: "Recuperar sesi\xF3n" },
      en: { title: "Fermentation", tabSession: "Session", tabFrames: "Frames", tabHistory: "History", tabDiagnostics: "Diagnostics", tabLogs: "Logs", modeOriginal: "Original", modeVision: "Computer vision", growthMeasure: "Measure dough growth in this session", growthMethod: "Detection method", growthCompare: "Compare methods", growthThreshold: "Brightness threshold", growthEdge: "Brightness edge", growthBrightPixels: "Bright pixels", growthVersion: "Analysis version", growthProcessing: "Processing session\u2026", growthReprocess: "Process / reprocess session", growthNotRun: "This session has not been analyzed yet", growthNoFrames: "No frames have been processed yet.", growthNoReliable: "No reliable measurements are available yet.", growthUnreliable: "Unreliable", growthConfidence: "Confidence", growthReference: "Reference", growthChart: "Visible height factor over time", growthPixelsHelp: "Bright pixels: counts gray values >=155 and detects the surface when at least 55% of the row exceeds this threshold.", fermenter: "Fermenter", current: "Current session", status: "Status", idle: "Stopped", lastCapture: "Last capture", nextCapture: "Next capture", temperature: "Temperature", humidity: "Humidity", session: "session", start: "Start", finish: "Finish", pause: "Pause", resume: "Resume", capture: "Capture now", explorer: "Frame explorer", history: "Session history", logs: "Logs and diagnostics", refresh: "Refresh", frames: "frames", video: "Video", regenerate: "Regenerate MP4", previewVideo: "Generate preview", download: "Download", first: "First", previous: "Previous", next: "Next", last: "Last", selectFrame: "Select a frame", play: "Play", stop: "Stop", compare: "Compare first/last", filter: "Filter by name", delete: "Delete", edit: "Edit name and notes", live: "Live video", stopLive: "Stop live video", clearLogs: "Clear logs", elapsed: "Elapsed", freeStorage: "Free storage", battery: "Battery", wifi: "Wi-Fi", minutesBetween: "Minutes between captures", fps: "FPS", dateTime: "Date and time", captureLogs: "View capture logs", timeline: "Full-session temperature and humidity timeline", compareSessions: "Compare two fermentations", selectAnother: "Select another fermentation", setA: "Set comparison A", setB: "Set comparison B", zoom: "Zoom", sessionDiagnostic: "Session diagnostic summary", duration: "Duration", failedCaptures: "Failed captures", successRate: "Success rate", captureTime: "Average/max capture time", photos: "Photos", folder: "Folder", videoValidation: "Video validation", viewVideoLogs: "View video generation logs", viewSessionLogs: "View session logs", videoOptions: "MP4 options", resolution: "Resolution", quality: "CRF quality", textPosition: "Text position", textSize: "Text size", textColor: "Text color", showDate: "Show time (HH:MM)", showElapsed: "Show elapsed time", showTemperature: "Show temperature", showHumidity: "Show humidity", manualDiagnostics: "Manual diagnostics", test: "Test", includeMedia: "Include photos and videos (large ZIP)", exportLogs: "Export filtered logs", matchingRecords: "matching records", older: "Older", newer: "Newer", allLevels: "All levels", searchLogs: "Search logs", sessionId: "Session ID", operationId: "Operation ID", component: "Component", from: "From", to: "To", pauseUpdates: "Pause updates", resumeUpdates: "Resume updates", autoscroll: "Autoscroll", copy: "Copy", logLevel: "Log level", result: "Result", allResults: "All results", success: "Success", failure: "Failure", diagnostics: "diagnostics", export: "export", on: "on", off: "off", errors: "errors", warnings: "warnings", noReadings: "No readings recorded for", temperatureStatsUnavailable: "Temperature statistics unavailable", temperatureAverage: "Temperature average", temperatureMinimum: "minimum", temperatureMaximum: "maximum", bothReadings: "Both sessions need at least two", latestPhoto: "Latest photo", sessionDescription: "Session name or description", sessionThumbnail: "Session thumbnail", inProgress: "in progress", editNamePrompt: "Session name", editNotesPrompt: "Session notes", confirmDelete: "Permanently delete this session and all its files?", lastCaptureError: "Last capture error", unchangedCapture: "The image is identical to the previous one, so a new capture cannot be confirmed. Check the current view in the camera integration or app.", liveError: "Live video unavailable", copyPath: "Copy absolute path", startDate: "Start", endDate: "End", selectedImage: "Selected frame", firstFrame: "First frame", lastFrame: "Last frame", selectedFrameComparison: "Frame comparison", passed: "passed", notGenerated: "not generated", frameCount: "Frames", sensorsCsv: "Sensors CSV", minutes: "minutes", seconds: "s", previewCapture: "Take a preview still (not saved)", previewNotSaved: "Kept temporarily until HA restarts or you take another preview", rotation: "Rotate image (degrees)", working: "Working\u2026", captureWorking: "Capturing image\u2026", previewReady: "Preview updated", showLatestPreview: "Show latest preview", closePreview: "Close preview", recoverSession: "Recover session" }
    };
    return words[lang]?.[key] || words.en[key] || key;
  }
  render() {
    const item = this.current, session = this.chosen, frame = this.selectedFrame, last = item?.session?.last_frame;
    const media = `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(this.sessionId)}/`;
    const tab = (key, label) => b2`<button role="tab" aria-selected=${this.activeTab === key ? "true" : "false"} @click=${() => this.activeTab = key}>${this.t(label)}</button>`;
    return b2`<main><h1>${this.t("title")}</h1>${this.error ? b2`<section class="ERROR" role="alert">${this.error}</section>` : ""}
      <section class="toolbar"><label>${this.t("fermenter")} </label><select .value=${this.selected} @change=${async (e6) => {
      this.selected = e6.target.value;
      this.sessionId = "";
      this.frameIndex = 0;
      this.image = "";
      await this.load();
    }}>${this.entries.map((entry) => b2`<option value=${entry.id}>${entry.name}</option>`)}</select><button @click=${() => this.load()}>${this.t("refresh")}</button></section>
      <nav class="tabs" role="tablist" aria-label=${this.t("title")}>${tab("session", "tabSession")}${tab("frames", "tabFrames")}${tab("history", "tabHistory")}${tab("diagnostics", "tabDiagnostics")}${tab("logs", "tabLogs")}</nav>

      <section class="tab-panel" role="tabpanel" ?hidden=${this.activeTab !== "session"}><h2>${this.t("current")}</h2>
        <p>${this.t("status")}: <b>${item?.session?.status || this.t("idle")}</b> · ${item?.session?.frame_count || 0} ${this.t("frames")}</p>
        <p>${this.t("lastCapture")}: ${last?.time || "\u2014"}</p><p>${this.t("nextCapture")}: ${this.countdown(item?.session?.status === "running" ? item.session.next_capture_at : void 0)} · ${item?.session?.next_capture_at ? new Date(item.session.next_capture_at).toLocaleTimeString() : "\u2014"}</p>
        <p>${this.t("elapsed")}: ${item?.session?.started ? Math.max(0, Math.floor(((item.session.ended ? new Date(item.session.ended).getTime() : this.now) - new Date(item.session.started).getTime()) / 6e4)) + ` ${this.t("minutes")}` : "\u2014"} · ${this.t("freeStorage")}: ${this.formatBytes(item?.free_space_bytes)}</p>
        <div class="toolbar"><button ?disabled=${this.previewBusy || !item} @click=${() => this.takePreview()}>${this.previewBusy ? this.t("captureWorking") : this.t("previewCapture")}</button><small role="status">${this.previewMessage}</small></div>
        ${item?.latest_preview_capture ? b2`<div class="toolbar"><button @click=${() => this.previewVisible = !this.previewVisible}>${this.t(this.previewVisible ? "closePreview" : "showLatestPreview")}</button></div>${this.previewVisible ? b2`<p>${item.latest_preview_capture.time} · ${item.latest_preview_capture.freshness}</p>${item.latest_preview_capture.changed_since_previous === false ? b2`<p class="WARNING">${this.t("unchangedCapture")}</p>` : ""}<div class="preview-view"><button class="preview-close" aria-label=${this.t("closePreview")} @click=${() => this.previewVisible = false}>× ${this.t("closePreview")}</button><img ${authenticatedMedia(this.hass, `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/preview.jpg?v=${encodeURIComponent(item.latest_preview_capture.id)}`, this.rotationDegrees)} alt=${this.t("previewCapture")}></div><small>${this.t("previewNotSaved")}</small>` : ""}` : ""}
        <p><label>${this.t("sessionDescription")} <input maxlength="120" .value=${this.newSessionName} @input=${(e6) => this.newSessionName = e6.target.value}></label></p>
        <p><label><input type="checkbox" .checked=${item?.active ? item.session?.measure_growth !== false : this.growthEnabled} @change=${(e6) => this.setGrowthEnabled(e6.target.checked)}> ${this.t("growthMeasure")}</label></p>
        <div class="toolbar"><button ?disabled=${this.busy || !item} @click=${() => item?.active ? this.act("finish") : this.startSession()}>${this.busy ? this.t("working") : item?.active ? this.t("finish") : this.t("start")}</button><button ?disabled=${this.busy || item?.session?.status !== "running"} @click=${() => this.act("pause")}>${this.t("pause")}</button><button ?disabled=${this.busy || item?.session?.status !== "paused"} @click=${() => this.act("resume")}>${this.t("resume")}</button><button ?disabled=${this.busy || !item?.active} @click=${() => this.act("capture")}>${this.t("capture")}</button></div>
        <p><label>${this.t("minutesBetween")} <input type="number" min="1" max="1440" .value=${String(Math.max(1, Math.round((item?.interval || 300) / 60)))} @change=${(e6) => this.ws("set_setting", { key: "interval", value: Number(e6.target.value) * 60 })}></label> <label>${this.t("fps")} <input type="number" min="1" max="60" .value=${String(item?.fps || 10)} @change=${(e6) => this.ws("set_setting", { key: "fps", value: Number(e6.target.value) })}></label></p>
        <label>${this.t("rotation")} <input type="number" min="0" max="359" .value=${String(this.rotationDegrees)} @change=${(e6) => {
      this.rotationDegrees = Number(e6.target.value);
      void this.setVideoPreference("rotation_degrees", this.rotationDegrees);
    }}></label>
        <p>${this.t("temperature")}: ${last?.sensors?.temperature ? `${this.formatSensorValue("temperature", last.sensors.temperature.value)} ${last.sensors.temperature.unit || ""}` : "\u2014"} · ${this.t("humidity")}: ${last?.sensors?.humidity ? `${last.sensors.humidity.value} ${last.sensors.humidity.unit || ""}` : "\u2014"}</p><p>${this.t("battery")}: ${last?.sensors?.battery ? `${last.sensors.battery.value} ${last.sensors.battery.unit || ""}` : "\u2014"} · ${this.t("wifi")}: ${last?.sensors?.wifi ? `${last.sensors.wifi.value} ${last.sensors.wifi.unit || ""}` : "\u2014"}</p>
        ${item?.session?.last_capture_error ? b2`<p class="WARNING">${this.t("lastCaptureError")}: ${item.session.last_capture_error}</p>` : ""}${last?.changed_since_previous === false ? b2`<p class="WARNING">${this.t("unchangedCapture")}</p>` : ""}<small>${item?.camera || ""}</small>${item?.live_supported ? b2`<p><button @click=${() => this.toggleLive()}>${this.liveUrl ? this.t("stopLive") : this.t("live")}</button></p>${this.liveUrl ? b2`<video controls autoplay muted playsinline src=${this.liveUrl}></video>` : ""}` : ""}
      </section>

      <section class="tab-panel" role="tabpanel" ?hidden=${this.activeTab !== "frames"}><h2>${this.t("explorer")}</h2><div class="mode-tabs" role="tablist" aria-label=${this.t("explorer")}><button role="tab" aria-selected=${this.frameMode === "original" ? "true" : "false"} @click=${() => this.frameMode = "original"}>${this.t("modeOriginal")}</button><button role="tab" aria-selected=${this.frameMode === "vision" ? "true" : "false"} @click=${() => this.frameMode = "vision"}>${this.t("modeVision")}</button></div>
        <div class="mode-panel" ?hidden=${this.frameMode !== "original"}><select .value=${this.sessionId} @change=${(e6) => this.selectSession(e6.target.value)}>${this.sessions.map((s5) => b2`<option value=${s5.id}>${s5.name || s5.started} · ${s5.frame_count}</option>`)}</select>
          <div class="toolbar"><button @click=${() => this.selectFrame(0)}>${this.t("first")}</button><button @click=${() => this.selectFrame(this.frameIndex - 1)}>${this.t("previous")}</button><button @click=${() => this.selectFrame(this.frameIndex + 1)}>${this.t("next")}</button><button @click=${() => this.selectFrame(this.frameCount - 1)}>${this.t("last")}</button><button @click=${() => this.togglePlayback()}>${this.playing ? this.t("stop") : this.t("play")}</button><select .value=${String(this.speed)} @change=${(e6) => {
      this.speed = Number(e6.target.value);
      if (this.playing) this.startPlayback();
    }}>${[0.25, 0.5, 1, 2, 4].map((speed) => b2`<option value=${speed}>${speed}×</option>`)}</select><button @click=${async () => {
      this.compareIndex = this.compareIndex < 0 ? 1 : -1;
      if (this.compareIndex > 0) await this.loadComparisonFrames();
    }}>${this.t("compare")}</button><button @click=${() => this.setComparisonFrame("A")}>${this.t("setA")}</button><button @click=${() => this.setComparisonFrame("B")}>${this.t("setB")}</button><button @click=${() => this.zoom = this.zoom >= 2 ? 1 : this.zoom + 0.25}>${this.t("zoom")} ${this.zoom}×</button><button @click=${() => this.shadowRoot?.querySelector(".frame-image")?.requestFullscreen()}>⛶</button></div>
          <input type="range" min="0" max=${Math.max(0, this.frameCount - 1)} .value=${String(this.frameIndex)} aria-label=${this.t("selectFrame")} @input=${(e6) => this.selectFrame(Number(e6.target.value))} @change=${(e6) => this.selectFrame(Number(e6.target.value))}>
          <div class="frame-image">${this.image ? i6(this.image, b2`<img ${authenticatedMedia(this.hass, this.image, this.rotationDegrees)} alt=${this.t("selectedImage")}>`) : b2`<p>${frame?.file || this.t("selectFrame")}</p>`}</div>
          ${frame ? b2`<label>${this.t("dateTime")} <input type="datetime-local" .value=${new Date(new Date(frame.time).getTime() - (/* @__PURE__ */ new Date()).getTimezoneOffset() * 6e4).toISOString().slice(0, 16)} @change=${(e6) => this.selectNearestFrame(e6.target.value)}></label><p>${frame.time} · ${frame.elapsed_seconds != null ? `${Math.round(frame.elapsed_seconds / 60)} min` : ""} · ${this.formatFrameSensors(frame.sensors)}</p><a href="#" @click=${(e6) => {
      e6.preventDefault();
      void this.downloadMedia(this.image, frame.file);
    }}>${this.t("download")} JPG</a> <button @click=${() => this.openSessionLogs(this.sessionId, "capture", frame.operation_id)}>${this.t("captureLogs")}</button>` : ""}
          <details><summary>${this.t("timeline")}</summary>${this.sensorKeys().map((sensor) => this.sensorChart(sensor))}</details><details><summary>${this.t("compareSessions")}</summary><select .value=${this.compareSessionId} @change=${async (e6) => {
      this.compareSessionId = e6.target.value;
      await this.loadComparisonTimeline();
    }}><option value="">${this.t("selectAnother")}</option>${this.sessions.filter((candidate) => candidate.id !== this.sessionId).map((candidate) => b2`<option value=${candidate.id}>${candidate.name || candidate.started}</option>`)}</select>${this.compareSessionId ? this.sensorKeys().map((sensor) => this.compareSensorChart(sensor)) : ""}</details>
          ${this.compareIndex > 0 && this.firstFrame && this.lastFrame ? b2`<p>${this.firstFrame.time} ↔ ${this.lastFrame.time}</p><div class="grid"><img ${authenticatedMedia(this.hass, media + this.firstFrame.file, this.rotationDegrees)} alt=${this.t("firstFrame")}><img ${authenticatedMedia(this.hass, media + this.lastFrame.file, this.rotationDegrees)} alt=${this.t("lastFrame")}></div>` : ""}${this.compareFrameA && this.compareFrameB ? b2`<h3>${this.t("selectedFrameComparison")}</h3><div class="grid"><img ${authenticatedMedia(this.hass, `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(this.compareFrameA.sessionId)}/${encodeURIComponent(this.compareFrameA.frame.file)}`, this.rotationDegrees)}><img ${authenticatedMedia(this.hass, `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(this.compareFrameB.sessionId)}/${encodeURIComponent(this.compareFrameB.frame.file)}`, this.rotationDegrees)}></div>` : ""}
        </div><div class="mode-panel" ?hidden=${this.frameMode !== "vision"}>${this.growthView()}</div>
      </section>

      <section class="tab-panel" role="tabpanel" ?hidden=${this.activeTab !== "history"}><h2>${this.t("history")}</h2><div class="toolbar"><input placeholder=${this.t("filter")} .value=${this.filter} @input=${(e6) => this.filter = e6.target.value}><label>${this.t("from")} <input type="date" .value=${this.fromDate} @change=${(e6) => this.fromDate = e6.target.value}></label><label>${this.t("to")} <input type="date" .value=${this.toDate} @change=${(e6) => this.toDate = e6.target.value}></label></div>
        ${this.visibleSessions.map((s5) => b2`<article class="toolbar"><img ${authenticatedMedia(this.hass, `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(s5.id)}/thumbnail.jpg`, this.rotationDegrees)} class="session-thumb" loading="lazy" alt=${this.t("sessionThumbnail")}><div><p><button @click=${() => this.selectSession(s5.id)}>${s5.name || s5.started} · ${s5.status} · ${s5.frame_count} ${this.t("frames")}</button><button @click=${() => this.editSession(s5)}>${this.t("edit")}</button><button @click=${() => this.deleteSession(s5)}>${this.t("delete")}</button>${!item?.active && ["running", "paused"].includes(s5.status) ? b2`<button ?disabled=${this.busy} @click=${() => this.act("recover_session", { session_id: s5.id })}>${this.t("recoverSession")}</button>` : ""}</p><small>${s5.started} – ${s5.ended || this.t("inProgress")} · ${this.sessionStats(s5)}</small>${s5.notes ? b2`<p class="notes">${s5.notes}</p>` : ""}</div></article>`)}
        ${session ? b2`<details><summary>${this.t("sessionDiagnostic")}</summary><p>${this.t("status")}: ${session.status}; ${this.t("startDate")} ${session.started}; ${this.t("endDate")} ${session.ended || this.t("inProgress")}</p><p>${this.t("duration")}: ${Math.max(0, Math.floor(((session.ended ? new Date(session.ended).getTime() : Date.now()) - new Date(session.started).getTime()) / 1e3))} s · ${this.t("frameCount")}: ${session.frame_count} · ${this.t("failedCaptures")}: ${session.capture_error_count || 0} · ${this.t("successRate")}: ${Math.round(100 * session.frame_count / Math.max(1, session.frame_count + (session.capture_error_count || 0)))}%</p><p>${this.t("photos")}: ${this.formatBytes(session.capture_bytes_total)} · Video: ${this.formatBytes(session.video?.bytes)} · Logs: ${this.formatBytes(session.logs_bytes)}</p><p>${this.t("folder")}: ${session.path || "\u2014"}</p><p>${this.t("videoValidation")}: ${session.video?.validated ? this.t("passed") : session.video?.status || this.t("notGenerated")} · ${session.video?.duration_seconds || "\u2014"} ${this.t("seconds")} · ${session.video?.fps || "\u2014"} FPS · ${session.video?.resolution || "\u2014"} · ${session.video?.codec || "\u2014"} · ${session.video?.bitrate || "\u2014"}</p><button @click=${() => this.openSessionLogs(session.id)}>${this.t("viewSessionLogs")}</button></details>
          <a href="#" @click=${(e6) => {
      e6.preventDefault();
      void this.downloadMedia(media + "sensors.csv", "sensors.csv");
    }}>${this.t("sensorsCsv")}</a> · <a href="#" @click=${(e6) => {
      e6.preventDefault();
      void this.downloadMedia(media + "session.zip", "session.zip");
    }}>ZIP ${this.t("session")}</a><p>${this.t("video")}: ${session.video?.status || "\u2014"} · ${session.video?.progress ?? 0}%</p>
          ${session.video?.status === "generated" ? b2`<video ${authenticatedMedia(this.hass, media + "timelapse.mp4")} controls playsinline></video><a href="#" @click=${(e6) => {
      e6.preventDefault();
      void this.downloadMedia(media + "timelapse.mp4", "timelapse.mp4");
    }}>${this.t("download")} MP4</a>` : ""}
          ${["running", "paused"].includes(session.status) ? b2`<button ?disabled=${this.busy || session.preview_video?.status === "generating"} @click=${() => this.act("generate_video", { session_id: session.id, preview: true, fps: item?.fps || 10, resolution: this.videoResolution, quality: this.videoQuality, overlay_date: this.videoOverlayDate, overlay_elapsed: this.videoOverlayElapsed, overlay_temperature: this.videoOverlayTemperature, overlay_humidity: this.videoOverlayHumidity, overlay_position: this.videoOverlayPosition, overlay_size: this.videoOverlaySize, overlay_color: this.videoOverlayColor, rotation_degrees: this.rotationDegrees })}>${this.t("previewVideo")}</button> ${session.preview_video?.status || ""} ${session.preview_video?.progress ?? 0}%` : ""}${session.preview_video?.status === "generated" ? b2`<video ${authenticatedMedia(this.hass, media + "preview.mp4")} controls playsinline></video>` : ""}
          <fieldset><legend>${this.t("videoOptions")}</legend><label>${this.t("resolution")} <select .value=${this.videoResolution} @change=${(e6) => {
      this.videoResolution = e6.target.value;
      void this.setVideoPreference("video_resolution", this.videoResolution);
    }}><option value="original">Original</option><option>640x480</option><option>1280x720</option><option>1920x1080</option></select></label><label>${this.t("quality")} <input type="number" min="0" max="51" .value=${String(this.videoQuality)} @change=${(e6) => {
      this.videoQuality = Number(e6.target.value);
      void this.setVideoPreference("video_quality", this.videoQuality);
    }}></label><label>${this.t("textPosition")} <select .value=${this.videoOverlayPosition} @change=${(e6) => {
      this.videoOverlayPosition = e6.target.value;
      void this.setVideoPreference("overlay_position", this.videoOverlayPosition);
    }}>${["top_left", "top_right", "bottom_left", "bottom_right"].map((position) => b2`<option value=${position}>${position.replace("_", " ")}</option>`)}</select></label><label>${this.t("textSize")} <input type="number" min="12" max="72" .value=${String(this.videoOverlaySize)} @change=${(e6) => {
      this.videoOverlaySize = Number(e6.target.value);
      void this.setVideoPreference("overlay_size", this.videoOverlaySize);
    }}></label><label>${this.t("textColor")} <input type="color" .value=${this.videoOverlayColor} @change=${(e6) => {
      this.videoOverlayColor = e6.target.value;
      void this.setVideoPreference("overlay_color", this.videoOverlayColor);
    }}></label>${[["dateTime", "videoOverlayDate", "overlay_date"], ["elapsed", "videoOverlayElapsed", "overlay_elapsed"], ["showTemperature", "videoOverlayTemperature", "overlay_temperature"], ["showHumidity", "videoOverlayHumidity", "overlay_humidity"]].map(([label, key, setting]) => b2`<label><input type="checkbox" .checked=${Boolean(this[key])} @change=${(e6) => {
      this[key] = e6.target.checked;
      void this.setVideoPreference(setting, e6.target.checked);
    }}> ${this.t(label)}</label>`)}</fieldset><button ?disabled=${this.busy || !session} @click=${() => this.act("generate_video", { session_id: session.id, fps: item?.fps || 10, resolution: this.videoResolution, quality: this.videoQuality, overlay_date: this.videoOverlayDate, overlay_elapsed: this.videoOverlayElapsed, overlay_temperature: this.videoOverlayTemperature, overlay_humidity: this.videoOverlayHumidity, overlay_position: this.videoOverlayPosition, overlay_size: this.videoOverlaySize, overlay_color: this.videoOverlayColor, rotation_degrees: this.rotationDegrees })}>${this.t("regenerate")}</button>` : ""}
      </section>

      <section class="tab-panel" role="tabpanel" ?hidden=${this.activeTab !== "diagnostics"}><h2>${this.t("manualDiagnostics")}</h2>${["camera", "capture", "image_update", "sensors", "storage", "permissions", "space", "ffmpeg", "generate_video", "validate_session", "validate_photos", "validate_mp4"].map((probe) => b2`<button ?disabled=${["validate_session", "validate_photos", "validate_mp4"].includes(probe) && !session || probe === "validate_mp4" && !session?.video} @click=${() => this.runProbe(probe)}>${this.t("test")} ${probe}</button>`)}${this.probeResult ? b2`<pre class=${this.probeResult.ok ? "" : "ERROR"}>${JSON.stringify(this.probeResult, null, 2)}</pre>` : ""}</section>
      <section class="tab-panel" id="log-section" role="tabpanel" ?hidden=${this.activeTab !== "logs"}><h2>${this.t("logs")}</h2><p>${this.logErrors} ${this.t("errors")} · ${this.logWarnings} ${this.t("warnings")} · ${this.logTotal} ${this.t("matchingRecords")}</p><div class="toolbar"><label>${this.t("logLevel")} <select .value=${item?.log_level || "INFO"} @change=${(e6) => this.ws("set_log_level", { level: e6.target.value })}>${["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"].map((level) => b2`<option value=${level}>${level}</option>`)}</select></label><select .value=${this.logLevel} @change=${(e6) => {
      this.logLevel = e6.target.value;
      this.logPage = 0;
      void this.load();
    }}><option value="">${this.t("allLevels")}</option>${["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"].map((level) => b2`<option value=${level}>${level}</option>`)}</select><select .value=${this.logResult} @change=${(e6) => {
      this.logResult = e6.target.value;
      this.logPage = 0;
      void this.load();
    }}><option value="">${this.t("allResults")}</option><option value="success">${this.t("success")}</option><option value="error">${this.t("failure")}</option></select><input placeholder=${this.t("searchLogs")} .value=${this.logQuery} @change=${() => {
      this.logPage = 0;
      void this.load();
    }}><input placeholder=${this.t("sessionId")} .value=${this.logSessionId} @change=${(e6) => {
      this.logSessionId = e6.target.value;
      this.logPage = 0;
      void this.load();
    }}><input placeholder=${this.t("operationId")} .value=${this.logOperationId} @change=${(e6) => {
      this.logOperationId = e6.target.value;
      this.logPage = 0;
      void this.load();
    }}><input placeholder=${this.t("component")} .value=${this.logComponent} @change=${(e6) => {
      this.logComponent = e6.target.value;
      this.logPage = 0;
      void this.load();
    }}></div><button @click=${() => this.logsPaused = !this.logsPaused}>${this.logsPaused ? this.t("resumeUpdates") : this.t("pauseUpdates")}</button><button @click=${() => this.autoScroll = !this.autoScroll}>${this.t("autoscroll")}: ${this.t(this.autoScroll ? "on" : "off")}</button><button @click=${() => {
      this.logPage = Math.max(0, this.logPage - 1);
      void this.load();
    }} ?disabled=${this.logPage === 0}>${this.t("newer")}</button><button @click=${() => {
      this.logPage++;
      void this.load();
    }} ?disabled=${(this.logPage + 1) * 100 >= this.logTotal}>${this.t("older")}</button><button @click=${() => this.load()}>${this.t("refresh")}</button><button @click=${() => this.exportLogs()}>${this.t("exportLogs")}</button><label><input type="checkbox" .checked=${this.diagnosticIncludeMedia} @change=${(e6) => this.diagnosticIncludeMedia = e6.target.checked}> ${this.t("includeMedia")}</label><button @click=${() => this.exportDiagnostics()}>${this.t("download")} ${this.t("diagnostics")}</button><button @click=${() => window.confirm(`${this.t("clearLogs")}?`) && this.ws("clear_logs")}>${this.t("clearLogs")}</button>${this.diagnosticUrl ? b2`<a href="#" @click=${(e6) => {
      e6.preventDefault();
      void this.downloadMedia(this.diagnosticUrl, this.diagnosticUrl.split("/").at(-1) || "diagnostics.zip");
    }}>${this.t("download")} ${this.t("export")}</a>` : ""}<div class="log-list">${this.logs.map((row) => b2`<div class="log ${row.level}"><button @click=${() => this.copyText(JSON.stringify(row, null, 2))}>${this.t("copy")}</button>${row.details?.path || row.details?.file ? b2`<button @click=${() => this.copyText(row.details.path || row.details.file)}>${this.t("copyPath")}</button>` : ""}<details><summary>${row.timestamp} ${row.level} [${row.operation_id}] ${row.message}</summary><pre>${JSON.stringify(row.details || {}, null, 2)}</pre></details></div>`)}</div></section>
    </main>`;
  }
};
FermentationPanel.styles = i`
    :host{display:block;padding:clamp(12px,3vw,28px);color:var(--primary-text-color)}main{max-width:1180px;margin:auto}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px}.grid>section{min-width:0}
    section{background:var(--card-background-color);border-radius:16px;padding:18px;margin:12px 0;box-shadow:var(--ha-card-box-shadow)}
    button,select,input{font:inherit;padding:9px 12px;border-radius:9px;border:1px solid var(--divider-color);margin:4px;background:var(--card-background-color);color:var(--primary-text-color)}
    button{background:var(--primary-color);color:var(--text-primary-color);cursor:pointer}button[disabled]{opacity:.5;cursor:default}
    img{max-width:100%;max-height:68vh;width:auto;height:auto;object-fit:contain;display:block;margin:10px auto;border-radius:12px;transform-origin:center;transition:transform .15s}.session-thumb{width:112px;height:74px;object-fit:cover;margin:0 10px 0 0}video{width:100%;max-height:70vh}
    small{opacity:.75}.ERROR,.CRITICAL{color:var(--error-color)}.WARNING{color:var(--warning-color)}.log{font:12px monospace;white-space:pre-wrap;overflow-wrap:anywhere;border-bottom:1px solid var(--divider-color);padding:8px}.log-list{max-height:45vh;overflow:auto}
    input[type=range]{width:min(100%,700px)}.toolbar{display:flex;flex-wrap:wrap;align-items:center}.frame-image{width:100%;max-height:68vh;overflow:hidden;display:flex;align-items:center;justify-content:center}.frame-image img{max-width:100%;max-height:68vh}.notes{white-space:pre-wrap}
    .tabs{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 18px;border-bottom:1px solid var(--divider-color);padding-bottom:8px}.tabs button[aria-selected="true"]{background:var(--primary-color);font-weight:600}.tab-panel[hidden],.mode-panel[hidden]{display:none!important}.mode-tabs{display:flex;gap:8px;margin:8px 0 16px}.growth-view{min-width:0}.growth-chart{width:100%;margin:16px 0 24px}.growth-legend{display:flex;flex-wrap:wrap;gap:14px;margin:8px 0;font-size:.9em}.growth-legend span{display:inline-flex;align-items:center;gap:6px}.growth-legend i{display:inline-block;width:12px;height:12px;border-radius:50%}.growth-plot-row{display:grid;grid-template-columns:52px minmax(0,1fr);gap:8px;align-items:stretch}.growth-y-labels{display:flex;flex-direction:column;justify-content:space-between;text-align:right;font-size:.75em;padding:2px 0}.growth-plot{position:relative;width:100%;aspect-ratio:800/220;border-left:1px solid var(--divider-color);border-bottom:1px solid var(--divider-color);background:repeating-linear-gradient(to bottom,transparent 0,transparent calc(33.333% - 1px),var(--divider-color) 33.333%,transparent calc(33.333% + 1px),transparent 100%)}.growth-line{position:absolute;height:3px;transform-origin:left center;pointer-events:none;border-radius:3px;z-index:1}.growth-point{position:absolute;width:14px;height:14px;min-width:14px;padding:0;margin:-7px 0 0 -7px;border:2px solid var(--primary-background-color);border-radius:50%;z-index:2;cursor:pointer}.growth-x-labels{display:flex;justify-content:space-between;margin:5px 0 0 60px;font-size:.75em}.growth-result{min-width:0}.growth-result img{max-height:52vh}.preview-view{position:relative;max-width:100%;overflow:hidden;display:flex;align-items:center;justify-content:center;border-radius:12px;background:var(--primary-background-color)}.preview-view img{max-width:100%;max-height:55vh;object-fit:contain}.preview-close{position:absolute;z-index:1;right:8px;top:8px}
    .growth-line{display:block!important;height:4px!important;z-index:3!important}.growth-point{width:10px!important;height:10px!important;min-width:10px!important;margin:-5px 0 0 -5px!important}
    @media(max-width:600px){button,select,input{max-width:100%}section{padding:14px}}
  `;
__decorateClass([
  n4({ attribute: false })
], FermentationPanel.prototype, "hass", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "entries", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "sessions", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logs", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logPage", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logTotal", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logErrors", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logWarnings", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "selected", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "activeTab", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "frameMode", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "growthEnabled", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "growthMethod", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "growthVersion", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "growthVersions", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "growthData", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "growthBusy", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "sessionId", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "frameIndex", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "frameOffset", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "framePage", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "timeline", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "firstFrame", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "lastFrame", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "image", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "liveUrl", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "compareIndex", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "compareFrameA", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "compareFrameB", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "compareSessionId", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "comparisonTimeline", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "playing", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "speed", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "zoom", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "filter", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "fromDate", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "toDate", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "busy", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "error", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "diagnosticUrl", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "diagnosticIncludeMedia", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logsPaused", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logLevel", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logResult", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logQuery", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logSessionId", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logOperationId", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logComponent", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logStart", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "logEnd", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "autoScroll", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "probeResult", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "newSessionName", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "now", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoResolution", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoQuality", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoOverlayDate", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoOverlayElapsed", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoOverlayTemperature", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoOverlayHumidity", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoOverlayPosition", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoOverlaySize", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "videoOverlayColor", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "rotationDegrees", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "previewBusy", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "previewMessage", 2);
__decorateClass([
  r5()
], FermentationPanel.prototype, "previewVisible", 2);
FermentationPanel = __decorateClass([
  t3("fermentation-timelapse-panel")
], FermentationPanel);
export {
  FermentationPanel
};
/*! Bundled license information:

@lit/reactive-element/css-tag.js:
  (**
   * @license
   * Copyright 2019 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)

@lit/reactive-element/reactive-element.js:
lit-html/lit-html.js:
lit-element/lit-element.js:
@lit/reactive-element/decorators/custom-element.js:
@lit/reactive-element/decorators/property.js:
@lit/reactive-element/decorators/state.js:
@lit/reactive-element/decorators/event-options.js:
@lit/reactive-element/decorators/base.js:
@lit/reactive-element/decorators/query.js:
@lit/reactive-element/decorators/query-all.js:
@lit/reactive-element/decorators/query-async.js:
@lit/reactive-element/decorators/query-assigned-nodes.js:
lit-html/directive.js:
lit-html/async-directive.js:
  (**
   * @license
   * Copyright 2017 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)

lit-html/is-server.js:
  (**
   * @license
   * Copyright 2022 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)

@lit/reactive-element/decorators/query-assigned-elements.js:
lit-html/directives/keyed.js:
  (**
   * @license
   * Copyright 2021 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)

lit-html/directive-helpers.js:
  (**
   * @license
   * Copyright 2020 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)
*/
