'use strict';
// Stands in for the `vscode` module, which exists only inside VS Code: what the tests set and read back.
const Module = require('module');

class Emitter {
  constructor() { this.listeners = new Set(); this.event = (f) => { this.listeners.add(f); return { dispose: () => this.listeners.delete(f) }; }; }
  fire(e) { for (const f of [...this.listeners]) f(e); }
  dispose() {}
}
class Thing { constructor(...args) { this.args = args; } }
class Text extends Thing { appendText(text) { this.text = text; return this; } }
class TreeItem { constructor(label, collapsibleState) { this.label = label; this.collapsibleState = collapsibleState; } }
class Task { constructor(definition, scope, name, source, execution) { Object.assign(this, { definition, name, source, execution }); } }
class ProcessExecution { constructor(process, args, options) { Object.assign(this, { process, args, options }); } }

const state = { settings: {}, answers: [], shown: [], contexts: {}, tasks: [], panels: [], watched: [], installed: [], app: 'Visual Studio Code', folders: [], providers: {}, started: new Emitter(), ended: new Emitter() };
const say = (kind) => async (text, ...rest) => {
  state.shown.push({ kind, text, buttons: rest.filter((r) => typeof r === 'string'), options: rest.find((r) => typeof r === 'object') });
  const answer = state.answers.shift();
  return typeof answer === 'function' ? answer(text) : answer;
};

const vscode = {
  EventEmitter: Emitter, TreeItem, Task, ProcessExecution, ThemeIcon: Thing, ThemeColor: Thing, MarkdownString: Text, Range: Thing,
  TreeItemCollapsibleState: { None: 0, Collapsed: 1, Expanded: 2 }, StatusBarAlignment: { Left: 1 }, ViewColumn: { Active: -1, Beside: -2 }, TaskScope: { Workspace: 2 },
  DecorationRangeBehavior: {}, TaskRevealKind: {}, TaskPanelKind: {}, ConfigurationTarget: { Workspace: 2, WorkspaceFolder: 3 },
  Uri: { file: (fsPath) => ({ fsPath }), parse: (text) => ({ text }) },
  commands: { registerCommand() {}, async executeCommand(name, ...args) { if (name === 'setContext') state.contexts[args[0]] = args[1]; } },
  env: { get appName() { return state.app; }, asExternalUri: async (uri) => ({ scheme: 'http', authority: 'outside', toString: () => uri.text }) },
  extensions: { getExtension: (id) => (state.installed.includes(id) ? { id } : undefined), onDidChange() {} },
  McpStdioServerDefinition: class { constructor(label, command, args, env, version) { Object.assign(this, { label, command, args, env, version }); } },
  tasks: {
    onDidStartTaskProcess: state.started.event, onDidEndTaskProcess: state.ended.event,
    async executeTask(task) { state.tasks.push(task); return { task }; },
  },
  window: {
    visibleTextEditors: [], terminals: [],
    createOutputChannel: () => ({ appendLine() {}, show() {} }), onDidChangeVisibleTextEditors() {},
    createWebviewPanel: (type, title, column) => { const closed = new Emitter(); const panel = { title, column, shown: 1, webview: {}, reveal() { panel.shown += 1; }, onDidDispose: closed.event, dispose: () => closed.fire() }; state.panels.push(panel); return panel; },
    createTreeView: () => ({}), createTextEditorDecorationType: () => ({}), createStatusBarItem: () => ({ show() {} }),
    showInputBox: async (options) => { state.shown.push({ kind: 'input', options }); return state.answers.shift(); },
    showErrorMessage: say('error'), showInformationMessage: say('info'), showQuickPick: say('pick'),
  },
  workspace: {
    getConfiguration: () => ({
      get: (key) => state.settings[key],
      inspect: (key) => ({ defaultValue: false, workspaceFolderValue: state.settings[key] }),
      update: async (key, value) => { state.settings[key] = value; },
    }),
    get workspaceFolders() { return state.folders; }, onDidChangeConfiguration() {}, onDidChangeWorkspaceFolders() {}, onDidChangeTextDocument() {},
    createFileSystemWatcher: (pattern) => {
      const [made, changed, gone] = [new Emitter(), new Emitter(), new Emitter()];
      state.watched.push({ pattern: pattern.args[1], made, changed, gone });
      return { onDidCreate: made.event, onDidChange: changed.event, onDidDelete: gone.event, dispose() {} };
    },
  },
  lm: { registerMcpServerDefinitionProvider: (id, provider) => { state.providers[id] = provider; } },
  languages: { registerCodeLensProvider() {} },
  debug: { onDidChangeActiveStackItem() {}, registerDebugAdapterTrackerFactory() {} },
  RelativePattern: Thing,
};

const load = Module._load;
Module._load = (request, ...rest) => (request === 'vscode' ? vscode : load(request, ...rest));

module.exports = { state, reset() { Object.assign(state, { settings: {}, answers: [], shown: [], contexts: {}, tasks: [], panels: [], watched: [], installed: [], app: 'Visual Studio Code', folders: [], providers: {} }); vscode.window.terminals = []; delete vscode.debug.activeStackItem; }, window: vscode.window, debug: vscode.debug };
