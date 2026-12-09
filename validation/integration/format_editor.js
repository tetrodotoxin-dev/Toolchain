// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

"use strict";

const assert = require("assert");
const Module = require("module");

class CancellationTokenSource {
  constructor() {
    this.listeners = [];
    this.token = {
      isCancellationRequested: false,
      onCancellationRequested: (listener) => {
        this.listeners.push(listener);
        return { dispose() {} };
      },
    };
  }
  cancel() {
    this.token.isCancellationRequested = true;
    for (const listener of this.listeners) { listener(); }
  }
  dispose() {}
}

async function verify() {
  let provider;
  let resolve;
  let pending;
  const findings = [];
  const client = { format: async (...args) => {
    pending = args;
    return new Promise((done) => { resolve = done; });
  } };
  const disposable = { dispose() {} };
  const vscode = {
    CancellationTokenSource,
    Range: class { constructor(start, end) { this.start = start; this.end = end; } },
    TextEdit: { replace: (range, text) => ({ range, text }) },
    languages: {
      createDiagnosticCollection: () => ({ set: (...args) => findings.push(args), delete() {}, dispose() {} }),
      registerDocumentFormattingEditProvider: (selectors, value) => { provider = value; return disposable; },
    },
    window: { createOutputChannel: () => ({ appendLine() {}, dispose() {} }) },
    workspace: {
      isTrusted: true,
      getWorkspaceFolder: () => ({ uri: { fsPath: "project" } }),
      getConfiguration: () => ({ get: (name) => name }),
      onDidCloseTextDocument: () => disposable,
    },
  };
  const original = Module._load;
  Module._load = function(name, parent, ...rest) {
    if (name === "vscode") { return vscode; }
    if (name === "./client" && parent.filename.endsWith("extension.js")) { return client; }
    return original.call(this, name, parent, ...rest);
  };
  try {
    const context = { subscriptions: [] };
    require("../../source/vscode/formatter/extension").activate(context);
    const document = {
      uri: { fsPath: "value.cpp", toString: () => "file:///value.cpp" },
      version: 1, lineCount: 1,
      getText: () => "unsaved text",
      positionAt: (index) => index,
    };
    const token = new CancellationTokenSource().token;
    const stale = provider.provideDocumentFormattingEdits(document, {}, token);
    assert.strictEqual(pending[3], "unsaved text");
    document.version = 2;
    resolve({ output: "stale replacement", diagnostics: "" });
    assert.deepStrictEqual(await stale, []);
    const fresh = provider.provideDocumentFormattingEdits(document, {}, token);
    resolve({ output: "fresh replacement", diagnostics: "" });
    assert.strictEqual((await fresh)[0].text, "fresh replacement");
    const old = provider.provideDocumentFormattingEdits(document, {}, token);
    const oldToken = pending[5];
    const oldResolve = resolve;
    const newer = provider.provideDocumentFormattingEdits(document, {}, token);
    assert.strictEqual(oldToken.isCancellationRequested, true);
    oldResolve({ output: "old", diagnostics: "" });
    resolve({ output: "new", diagnostics: "" });
    assert.deepStrictEqual(await old, []);
    assert.strictEqual((await newer)[0].text, "new");
    vscode.workspace.isTrusted = false;
    assert.deepStrictEqual(await provider.provideDocumentFormattingEdits(document, {}, token), []);
    for (const subscription of context.subscriptions) { subscription.dispose(); }
  } finally {
    Module._load = original;
  }
  console.log("Editor rejects stale revisions, cancels older parses and preserves unsaved input.");
}

verify().catch((error) => { console.error(error); process.exitCode = 1; });
