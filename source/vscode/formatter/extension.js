// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

"use strict";

const vscode = require("vscode");
const path = require("path");
const client = require("./client");

// Keep findings beside the revision that produced them. The editor owns edits,
// undo history and saves; this provider never changes the file on disk.
function activate(context) {
  const findings = vscode.languages.createDiagnosticCollection("tetrodotoxin");
  const output = vscode.window.createOutputChannel("Tetrodotoxin Formatter");
  const pending = new Map();
  const provider = {
    async provideDocumentFormattingEdits(document, options, token) {
      const folder = vscode.workspace.getWorkspaceFolder(document.uri);
      if (!folder || !vscode.workspace.isTrusted) { return []; }

      // Saving a fixture must preserve its input, including deliberate errors.
      const relative = path.relative(folder.uri.fsPath, document.uri.fsPath);
      const spelling = process.platform === "win32" ? relative.toLowerCase() : relative;
      const segments = spelling.split(path.sep);
      if (segments[0] === "validation" && segments[1] === "data") {
        findings.delete(document.uri);
        return [];
      }
      const configuration = vscode.workspace.getConfiguration("tetrodotoxin.formatter", document.uri);
      const executable = configuration.get("executable");
      const style = configuration.get("style");
      if (!executable || !style) {
        throw new Error("Run bazel run :setup -- --editor to prepare the native formatter.");
      }
      const key = document.uri.toString();
      const previous = pending.get(key);
      if (previous) { previous.cancel(); }
      const cancellation = new vscode.CancellationTokenSource();
      const subscription = token.onCancellationRequested(() => cancellation.cancel());
      if (token.isCancellationRequested) { cancellation.cancel(); }
      pending.set(key, cancellation);
      const version = document.version;
      const source = document.getText();
      try {
        const result = await client.format(executable, style, document.uri.fsPath, source,
          folder.uri.fsPath, cancellation.token);
        if (!result || document.version !== version || cancellation.token.isCancellationRequested) { return []; }
        const diagnostics = [];
        for (const line of result.diagnostics.split(/\r?\n/)) {
          const match = line.match(/^(.*?):(\d+)(?::(\d+))?:\s*(.*)$/);
          if (!match) { continue; }
          if (match[1].toLowerCase() !== document.uri.fsPath.toLowerCase()) { continue; }
          const row = Math.min(document.lineCount - 1, Math.max(0, Number(match[2]) - 1));
          const range = document.lineAt(row).range;
          const severity = match[4].startsWith("warning:") ? vscode.DiagnosticSeverity.Warning : vscode.DiagnosticSeverity.Error;
          diagnostics.push(new vscode.Diagnostic(range, match[4], severity));
        }
        findings.set(document.uri, diagnostics);
        if (result.output === source) { return []; }
        const range = new vscode.Range(document.positionAt(0), document.positionAt(source.length));
        return [vscode.TextEdit.replace(range, result.output)];
      } catch (error) {
        if (!cancellation.token.isCancellationRequested) {
          output.appendLine(String(error));
          throw error;
        }
        return [];
      } finally {
        subscription.dispose();
        cancellation.dispose();
        if (pending.get(key) === cancellation) { pending.delete(key); }
      }
    },
  };
  context.subscriptions.push(findings, output,
    vscode.languages.registerDocumentFormattingEditProvider(
      [{ language: "c", scheme: "file" }, { language: "cpp", scheme: "file" }], provider),
    vscode.workspace.onDidCloseTextDocument((document) => {
      const cancellation = pending.get(document.uri.toString());
      if (cancellation) { cancellation.cancel(); }
      findings.delete(document.uri);
    }),
    { dispose() { for (const cancellation of pending.values()) { cancellation.cancel(); } } });
}

module.exports = { activate };
