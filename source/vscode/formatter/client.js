// Tetrodotoxin Project
// Copyright (c) 2023-present Matt Kaes and contributors

"use strict";

const { spawn } = require("child_process");

// Run one buffer revision without a shell or any write to its source file.
// Cancellation terminates the parser rather than leaving stale work queued.
function format(executable, style, file, source, root, token) {
  return new Promise((resolve, reject) => {
    const args = ["--style", style, "--stdin", file];
    const child = spawn(executable, args, {
      cwd: root,
      windowsHide: true,
      shell: false,
      env: { ...process.env, BUILD_WORKSPACE_DIRECTORY: root },
    });
    let output = "";
    let diagnostics = "";
    child.stdout.setEncoding("utf8");
    child.stderr.setEncoding("utf8");
    child.stdout.on("data", (data) => { output += data; });
    child.stderr.on("data", (data) => { diagnostics += data; });
    child.stdin.on("error", (error) => {
      if (error.code !== "EPIPE") { reject(error); }
    });
    const cancellation = token.onCancellationRequested(() => child.kill());
    child.on("error", reject);
    child.on("close", (status) => {
      cancellation.dispose();
      if (token.isCancellationRequested) {
        resolve(null);
      } else if (status === 0 || status === 1) {
        resolve({ output, diagnostics });
      } else {
        reject(new Error(diagnostics || `Formatter exited with status ${status}`));
      }
    });
    if (token.isCancellationRequested) {
      child.kill();
    } else {
      child.stdin.end(source, "utf8");
    }
  });
}

module.exports = { format };
