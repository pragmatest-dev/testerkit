'use strict';
// Stands in for the `vscode` module, which exists only inside VS Code: what the tests set and read back.
const Module = require('module');

class Emitter {
  constructor() { this.listeners = new Set(); this.event = (f) => { this.listeners.add(f); return { dispose: () => this.listeners.delete(f) }; }; }
  fire(e) { for (const f of [...this.listeners]) f(e); }
  dispose() {}
}
class Thing { constructor(...args) { this.args = args; } }
class TreeItem { constructor(label, collapsibleState) { this.label = label; this.collapsibleState = collapsibleState; } }
class Task { constructor(definition, scope, name, source, execution) { Object.assign(this, { definition, name, source, execution }); } }
class ProcessExecution { constructor(process, args, options) { Object.assign(this, { process, args, options }); } }

const state = { settings: {}, answers: [], shown: [], contexts: {}, tasks: [], started: new Emitter(), ended: new Emitter() };
const say = (kind) => async (text, ...rest) => {
  state.shown.push({ kind, text, buttons: rest.filter((r) => typeof r === 'string'), options: rest.find((r) => typeof r === 'object') });
  return state.answers.shift();
};

const vscode = {
  EventEmitter: Emitter, TreeItem, Task, ProcessExecution, ThemeIcon: Thing, ThemeColor: Thing, MarkdownString: Thing, Range: Thing,
  TreeItemCollapsibleState: { None: 0, Collapsed: 1, Expanded: 2 }, StatusBarAlignment: { Left: 1 }, TaskScope: { Workspace: 2 },
  DecorationRangeBehavior: {}, TaskRevealKind: {}, TaskPanelKind: {}, ConfigurationTarget: { Workspace: 2 },
  Uri: { file: (fsPath) => ({ fsPath }), parse: (text) => ({ text }) },
  commands: { async executeCommand(name, ...args) { if (name === 'setContext') state.contexts[args[0]] = args[1]; } },
  extensions: { getExtension: () => undefined },
  tasks: {
    onDidStartTaskProcess: state.started.event, onDidEndTaskProcess: state.ended.event,
    async executeTask(task) { state.tasks.push(task); return { task }; },
  },
  window: {
    visibleTextEditors: [], terminals: [],
    createTreeView: () => ({}), createTextEditorDecorationType: () => ({}), createStatusBarItem: () => ({ show() {} }),
    showInputBox: async (options) => { state.shown.push({ kind: 'input', options }); return state.answers.shift(); },
    showErrorMessage: say('error'), showInformationMessage: say('info'), showQuickPick: say('pick'),
  },
  workspace: { getConfiguration: () => ({ get: (key) => state.settings[key] }) },
};

const load = Module._load;
Module._load = (request, ...rest) => (request === 'vscode' ? vscode : load(request, ...rest));

module.exports = { state, reset() { Object.assign(state, { settings: {}, answers: [], shown: [], contexts: {}, tasks: [] }); vscode.window.terminals = []; }, window: vscode.window };
