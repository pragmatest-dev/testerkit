'use strict';
// One `testerkit mcp serve` process, spoken to over stdin / stdout (JSON-RPC, one message a line).
const cp = require('child_process');

class Mcp {
  constructor(command, cwd, log) {
    this.pending = new Map();
    this.nextId = 1;
    this.dead = null;
    this.child = cp.spawn(command, ['mcp', 'serve'], {
      cwd, windowsHide: true,
      env: { ...process.env, FASTMCP_SHOW_CLI_BANNER: 'false', FASTMCP_CHECK_FOR_UPDATES: 'off' },
    });
    let buffer = '';
    this.child.stdout.setEncoding('utf8');
    this.child.stdout.on('data', (chunk) => {
      buffer += chunk;
      let end;
      while ((end = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, end).trim();
        buffer = buffer.slice(end + 1);
        if (line) this.receive(line, log);
      }
    });
    this.child.stderr.on('data', (chunk) => log(String(chunk).trimEnd()));
    this.child.stdin.on('error', () => {});
    this.child.on('error', (e) => this.fail(e));
    this.child.on('exit', (code) => this.fail(new Error('testerkit mcp serve ended (' + code + ')')));
    this.ready = this.request('initialize', {
      protocolVersion: '2025-06-18',
      capabilities: {},
      clientInfo: { name: 'testerkit-vscode', version: require('./package.json').version },
    }).then(() => this.send({ method: 'notifications/initialized' }));
    this.ready.catch(() => {});
  }

  receive(line, log) {
    let message;
    try { message = JSON.parse(line); } catch (_) { log(line); return; }
    const waiting = this.pending.get(message.id);
    if (!waiting) return;
    this.pending.delete(message.id);
    if (message.error) waiting.reject(new Error(message.error.message));
    else waiting.resolve(message.result);
  }

  fail(error) {
    this.dead = this.dead || error;
    for (const waiting of this.pending.values()) waiting.reject(this.dead);
    this.pending.clear();
  }

  send(message) { this.child.stdin.write(JSON.stringify({ jsonrpc: '2.0', ...message }) + '\n'); }

  request(method, params) {
    if (this.dead) return Promise.reject(this.dead);
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.send({ id, method, params });
    });
  }

  /** The tool's structured answer; an error answer throws with its own words. */
  async call(name, args) {
    await this.ready;
    const result = await this.request('tools/call', { name, arguments: args });
    const answer = result.structuredContent;
    if (result.isError) {
      throw new Error((answer && answer.detail) || (result.content?.[0]?.text ?? name + ' failed'));
    }
    return answer;
  }

  dispose() { this.child.stdin.end(); this.child.kill(); }
}

module.exports = { Mcp };
