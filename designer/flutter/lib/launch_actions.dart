import 'dart:async';

import 'package:flutter/foundation.dart' show listEquals, mapEquals, setEquals;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'app_link.dart' if (dart.library.js_interop) 'app_link_web.dart';
import 'projection.dart' show Data, Request;

const _desktop = 'flutter_native';
const _web = 'flutter_web';
const _terminal = 'terminal';

/// Resolve a saved section at exactly one use. The
/// definition remains separate from the page tree used for source edits.
({Data root, String section})? placedSection(
  Data doc,
  Data call,
  List<int> path,
) {
  final kind = call['kind'];
  if (!const {'section', 'table_section', 'form_section'}.contains(kind) ||
      doc['page_parameter'] != null)
    return null;
  final name = call['properties']?['section']?['value'];
  if (name is! String) return null;
  final section = (doc['sections'] as List? ?? const [])
      .cast<Data>()
      .where((s) => s['name'] == name)
      .singleOrNull;

  if (section == null ||
      section['root'] is! Data ||
      (section['uses'] as List? ?? const [])
              .where(
                (use) =>
                    use['page'] == doc['name'] &&
                    listEquals(use['path'] as List?, path),
              )
              .length !=
          1)
    return null;
  final Data root = section['root'];
  if (kind == 'section') {
    if (section['reader'] != null || section['writer'] != null) return null;
    return (root: root, section: name);
  }
  final form = kind == 'form_section';
  final role = form ? 'form' : 'table';
  final control = section[form ? 'writer' : 'reader'];
  if (control is! Data || section[form ? 'reader' : 'writer'] != null)
    return null;
  if (control['node'] case [final int index]) {
    final children = section['root']?['children'];
    if (children is! List ||
        root['kind'] != 'column' ||
        index != 1 ||
        children.length != 2 ||
        children.first['kind'] != 'heading')
      return null;
    final node = children[index];
    final key = node?['properties']?['key']?['value'];
    if (key is! String || key.isEmpty) return null;
    if (doc['actor'] != null) {
      final controls = (doc['controls'] as List? ?? const []).cast<Data>();
      if (!controls.any(
        (fact) =>
            fact['kind'] == role &&
            listEquals(fact['node'] as List?, [...path, index]) &&
            const [
              'target',
              'path',
              'line',
              'receives_actor',
            ].every((k) => fact[k] == control[k]),
      ))
        return null;
    } else if (control['receives_actor'] != false) {
      return null;
    }
    if (node is! Data ||
        node['kind'] != role ||
        node['library_target'] != null ||
        control['target'] is! String ||
        node['target'] != control['target'])
      return null;
    return (root: root, section: name);
  }
  return null;
}

/// The studio session has at most one running child. Share only this flag.
/// Each dialog fetches current status before offering Stop or a fresh review.
class LaunchStatus extends StatefulWidget {
  const LaunchStatus({super.key, required this.child});
  final Widget child;
  @override
  State<LaunchStatus> createState() => _LaunchStatusState();
}

class _LaunchStatusState extends State<LaunchStatus> {
  final running = ValueNotifier(false);

  @override
  void dispose() {
    running.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      _Running(notifier: running, child: widget.child);
}

class _Running extends InheritedNotifier<ValueNotifier<bool>> {
  const _Running({required super.notifier, required super.child});
}

/// Keep one pair of controls in the toolbar. Nothing opens or runs at startup.
class LaunchActions extends StatefulWidget {
  LaunchActions({
    super.key,
    required this.call,
    required int? target,
    required Data? document,
    String? focusNode,
    this.enableRun = true,
    this.busy = false,
    this.dirty = false,
  }) : statusOnly = false,
       _selection = target == null || document == null
           ? null
           : _Selection(
               'runreview',
               'run',
               {
                 'target': target,
                 'revision': document['revision'],
                 if (focusNode != null) 'focus_node': focusNode,
               },
               document['name'],
               file: document['file'],
               page: document['page'] == null ? null : document,
             );

  LaunchActions.module({
    super.key,
    required this.call,
    required String scope,
    required List<String> functions,
    String? visualRevision,
    Data? focus,
    this.enableRun = true,
    this.busy = false,
    this.dirty = false,
  }) : statusOnly = false,
       _selection = _Selection(
         'adaptive_run_review',
         'adaptive_run',
         {
           'scope': scope,
           if (focus != null) 'focus': focus,
           if (visualRevision != null) 'visual_revision': visualRevision,
         },
         scope.replaceAll('/', '.').replaceFirst(RegExp(r'\.py$'), ''),
         functions: List.of(functions),
       );

  /// Opens a scoped picker. Any later module launch is a separate decision.
  LaunchActions.project({
    super.key,
    required this.call,
    required String package,
    bool alongsideModule = false,
    this.busy = false,
  }) : statusOnly = false,
       enableRun = true,
       dirty = false,
       _selection = _Selection(
         'project_browser_review',
         'project_browser_start',
         {'package': package},
         package.isEmpty ? 'Project' : package,
         secondary: alongsideModule,
       );

  LaunchActions.library({
    super.key,
    required this.call,
    required String module,
    required String name,
    required String revision,
    required Map<String, String> types,
    String? origin,
    String? source,
    this.enableRun = true,
    this.busy = false,
    this.dirty = false,
  }) : statusOnly = false,
       _selection = _Selection(
         'libraryreview',
         'libraryrun',
         {
           'module': module,
           'name': name,
           'revision': revision,
           'types': Map.of(types),
         },
         '$module.$name',
         origin: origin,
         librarySource: source,
       );

  /// Lets the explorer stop a running app even after changing selections.
  const LaunchActions.status({super.key, required this.call, this.busy = false})
    : _selection = null,
      enableRun = true,
      dirty = false,
      statusOnly = true;

  final Request call;
  final bool enableRun, statusOnly;
  final bool busy;
  final bool dirty;
  final _Selection? _selection;

  @override
  State<LaunchActions> createState() => _LaunchActionsState();
}

class _Selection {
  const _Selection(
    this.review,
    this.launch,
    this.fields,
    this.name, {
    this.functions,
    this.file,
    this.page,
    this.origin,
    this.librarySource,
    this.secondary = false,
  });
  final String review, launch, name;
  final Data fields;
  final List<String>? functions;
  final String? file, origin, librarySource;
  final Data? page;

  final bool secondary;

  bool get source => launch == 'run';
  bool get browser => launch == 'project_browser_start';
  String get browserLabel =>
      fields['package'] == '' ? 'project browser' : 'package browser';

  String? get location {
    if (fields['focus_node'] case final String path) {
      final parts = path.split('/');
      return [
        'component ${parts.first}',
        if (parts.length > 1) parts.skip(1).join(' '),
      ].join(' · ');
    }
    if (fields['focus'] case final Map f)
      return "${f['kind']} ${f['name']}${f['field'] == null ? '' : '.${f['field']}'}";
    return null;
  }

  bool matches(Data result, String? value) {
    if (result['focus_node'] != fields['focus_node'] ||
        result['visual_revision'] != fields['visual_revision'] ||
        !mapEquals(result['focus'] as Map?, fields['focus'] as Map?))
      return false;
    if (browser) {
      return result['package'] == fields['package'] &&
          result['name'] == name &&
          result['target'] == name &&
          result['route'] == '/' &&
          result['file'] == null &&
          result['functions'] == null &&
          result['review'] is String &&
          (result['review'] as String).trim().isNotEmpty;
    }
    if (source) {
      if (!_matchesPage(result, value)) return false;
      return result['name'] == name &&
          result['target'] == fields['target'] &&
          (file == null || file == result['file']) &&
          result['file'] is String &&
          (result['file'] as String).isNotEmpty;
    }
    if (functions case final names?) {
      final listed = (result['functions'] as List).cast<String>();
      return result['name'] == name &&
          result['file'] == fields['scope'] &&
          (names.isNotEmpty ||
              (fields['visual_revision'] as String?)?.isNotEmpty == true) &&
          names.length == listed.length &&
          listed.toSet().length == listed.length &&
          setEquals(names.toSet(), listed.toSet());
    }
    return result['target'] == name &&
        origin != null &&
        origin!.isNotEmpty &&
        result['origin'] == origin &&
        const {'project', 'installed', 'stdlib'}.contains(librarySource) &&
        result['source'] == librarySource &&
        result['review'] is String &&
        mapEquals(fields['types'] as Map, result['types'] as Map);
  }

  // Review the same saved page and placement that opened this dialog.
  // Nothing in this comparison becomes an argument to a live provider.
  bool _matchesPage(Data result, String? value) {
    final parameter = page?['page_parameter'];
    if (result['page_parameter'] != parameter ||
        result['page_param'] != value ||
        result['page_template'] !=
            (parameter == null ? null : page?['page']['route']))
      return false;
    final doc = page;
    final context = result['page_context'];
    if (doc == null) return context == null && result['sign_in'] != true;
    final route = doc['page']['route'];
    final actor = doc['actor'];
    if (file == null ||
        route is! String ||
        context is! Data ||
        (parameter == null
            ? result['route'] != route
            : (actor != null ||
                  value == null ||
                  !route.endsWith('/{$parameter}') ||
                  result['route'] !=
                      '${route.substring(0, route.lastIndexOf('/'))}/$value')) ||
        result['sign_in'] != (actor != null) ||
        context['revision'] != doc['revision'] ||
        !mapEquals(context['actor'] as Map?, actor as Map?))
      return false;
    bool opaque(Data node) =>
        node['kind'] == 'opaque' ||
        ((node['children'] as List?) ?? const []).cast<Data>().any(opaque);
    Data node = doc['page']['root'];
    if (opaque(node) != context['opaque']) return false;
    final address = fields['focus_node'] as String?;
    if (address == null) return context['focus'] == null;
    final parts = address.split('/');
    if (parameter != null &&
        (doc['numeric_focus'] as List?)?.contains(parts.first) != true)
      return false;
    final path = parts.first.split('.').skip(1).map(int.parse).toList();
    String? section;
    for (final (depth, index) in path.indexed) {
      if (const {
        'section',
        'form_section',
        'table_section',
      }.contains(node['kind'])) {
        if (section != null) return false;
        final placed = placedSection(doc, node, path.sublist(0, depth));
        if (placed == null) return false;
        section = placed.section;
        node = placed.root;
      }
      final children = node['children'];
      if (children is! List || index < 0 || index >= children.length)
        return false;
      node = children[index];
    }
    if (parts.length > 1 &&
        (node['kind'] != 'form' ||
            !(switch (parts.skip(1).toList()) {
              ['action'] || ['result'] => true,
              ['field', final name] =>
                (node['fields'] as List?)?.contains(name) == true,
              _ => false,
            })))
      return false;
    return node['kind'] != 'opaque' &&
        mapEquals(context['focus'] as Map?, {
          'kind': node['kind'],
          if (parts.length > 1) 'part': parts[1],
          if (parts.length > 2) 'field': parts[2],
          'binding': node['binding'],
          'target': node['target'],
          'section': section ?? node['properties']?['section']?['value'],
          'key': node['properties']?['key']?['value'],
        });
  }

  Iterable<Widget> pageDetails(Data context) sync* {
    if (context['actor'] case final Data actor) {
      yield Text(
        "Sign-in required. Provider ${actor['name']} in ${actor['path']} at line ${actor['line']}. Verify authorization in each action and reader.",
      );
    } else {
      yield const Text('No identity provider is attached to this page.');
    }
    if (context['focus'] case final Data focus) {
      final name = focus['target'] ?? focus['section'];
      yield Text(
        [
          focus['kind'],
          if (name != null) name,
          if (focus['section'] != null && focus['target'] != null)
            "in section ${focus['section']}",
          if (focus['binding'] != null) "binding ${focus['binding']}",
          if (focus['key'] != null) "key ${focus['key']}",
          if (focus['part'] != null)
            [
              focus['part'],
              if (focus['field'] != null) focus['field'],
            ].join(' '),
        ].join(' · '),
      );
      final address = (fields['focus_node'] as String).split('/').first;
      for (final control
          in (page?['controls'] as List? ?? const []).cast<Data>()) {
        final path = [0, ...control['node']].join('.');
        if (path == address || path.startsWith('$address.')) {
          final scope = control['receives_actor'] == true
              ? 'receives identity'
              : 'no identity parameter';
          yield Text("${control['target']} in ${control['path']} · $scope");
        }
      }
    }
    if (context['opaque'] == true) {
      yield _notice(
        'This page includes Python that studio cannot inspect. Opening the page can run that code. Review it in your editor first.',
      );
    }
  }

  Data start(String approval) => {
    'op': launch,
    if (launch != 'libraryrun')
      for (final field in fields.entries)
        if (!const {
          'visual_revision',
          'focus',
          'focus_node',
        }.contains(field.key))
          field.key: field.value,
    'approval': approval,
    'trust': true,
  };
}

class _LaunchActionsState extends State<LaunchActions> {
  bool local = false;

  @override
  Widget build(BuildContext context) {
    final selected = widget._selection;
    final shared = context
        .dependOnInheritedWidgetOfExactType<_Running>()
        ?.notifier;
    final active = shared?.value ?? local;
    // Leave a single status button in the toolbar or at the page root.
    if (shared != null &&
        active &&
        (selected?.location != null || selected?.secondary == true)) {
      return const SizedBox.shrink();
    }
    return Wrap(
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        if (selected != null && selected.source && selected.location == null)
          IconButton(
            tooltip: 'View Python location',
            icon: const Icon(Icons.code),
            onPressed: widget.busy
                ? null
                : () => showDialog<void>(
                    context: context,
                    builder: (_) => _SourceDialog(widget.call, selected.fields),
                  ),
          ),
        if (widget.enableRun &&
            (selected != null || active || widget.statusOnly))
          TextButton.icon(
            icon: Icon(
              active || widget.statusOnly
                  ? Icons.stop_circle_outlined
                  : selected?.browser == true
                  ? Icons.account_tree_outlined
                  : Icons.play_arrow,
            ),
            label: Text(
              widget.statusOnly
                  ? 'App status'
                  : active
                  ? 'Running app'
                  : selected?.browser == true
                  ? 'Run ${selected!.browserLabel}'
                  : selected?.location != null
                  ? 'Run from ${selected!.location}'
                  : 'Run app',
            ),
            onPressed: widget.busy
                ? null
                : () => showDialog<void>(
                    context: context,
                    builder: (_) => _RunDialog(
                      widget.call,
                      selected,
                      widget.dirty,
                      (value) {
                        if (!mounted) return;
                        if (shared != null) {
                          shared.value = value;
                        } else if (value != local) {
                          setState(() => local = value);
                        }
                      },
                    ),
                  ),
          ),
      ],
    );
  }
}

String _message(Object error) => error is FormatException
    ? error.message
    : 'Lost contact with hug studio. Check the project before trying again.';

Widget _notice(String text) => Semantics(liveRegion: true, child: Text(text));

class _Copy extends StatefulWidget {
  const _Copy(this.label, this.value);
  final String label, value;

  @override
  State<_Copy> createState() => _CopyState();
}

class _CopyState extends State<_Copy> {
  String? result;

  @override
  Widget build(BuildContext context) => TextButton.icon(
    icon: const Icon(Icons.copy),
    label: Text(result ?? widget.label),
    onPressed: () async {
      try {
        await Clipboard.setData(ClipboardData(text: widget.value));
        if (mounted) setState(() => result = 'Copied');
      } catch (_) {
        if (mounted) setState(() => result = 'Copy failed. Try again');
      }
    },
  );
}

Future<void> showPython(BuildContext context, Request call, Data selection) =>
    showDialog<void>(
      context: context,
      builder: (_) => _SourceDialog(call, selection),
    );

class _SourceDialog extends StatefulWidget {
  const _SourceDialog(this.call, this.selection);
  final Request call;
  final Data selection;

  @override
  State<_SourceDialog> createState() => _SourceState();
}

class _SourceState extends State<_SourceDialog> {
  String? location, editor, message;
  bool busy = true;

  @override
  void initState() {
    super.initState();
    request('location');
  }

  Future<void> request(String op) async {
    try {
      final reply = await widget.call({'op': op, ...widget.selection});
      if (!mounted) return;
      final file = reply['file'];
      final line = reply['line'];
      if (file is! String || file.isEmpty || line is! int || line < 1) {
        throw const FormatException(
          'Refresh the project to check the Python location.',
        );
      }
      if (op == 'location') {
        location = '$file:$line';
        editor = reply['editor'] as String?;
      } else {
        if (reply['opened'] != true || '$file:$line' != location) {
          throw const FormatException(
            'Could not confirm this location. Check your editor.',
          );
        }
        message =
            'Sent to $editor. Refresh from disk after saving your Python.';
        editor = null;
      }
    } catch (error) {
      message = _message(error);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Python source'),
    scrollable: true,
    content: SizedBox(
      width: 420,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 12,
        children: [
          if (location != null) ...[
            SelectableText(
              location!,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            _Copy('Copy location', location!),
            if (editor != null)
              const Text(
                'Your editor can load project settings and plugins. Only open projects you trust.',
              )
            else if (message == null)
              const SelectableText(
                'Open this location in your editor. To enable direct opening, set HUG_DESIGNER_EDITOR to a trusted executable outside the project and HUG_DESIGNER_EDITOR_KIND to its adapter, then restart hug studio.',
              ),
          ],
          if (busy) const LinearProgressIndicator(),
          if (message != null) _notice(message!),
        ],
      ),
    ),
    actions: [
      TextButton(
        autofocus: true,
        onPressed: Navigator.of(context).pop,
        child: const Text('Close'),
      ),
      if (editor != null)
        FilledButton(
          onPressed: busy
              ? null
              : () {
                  if (busy) return;
                  setState(() => busy = true);
                  request('jump');
                },
          child: Text('Open in $editor'),
        ),
    ],
  );
}

// The fragment authorizes a live local session. Never render or log it.
String? _privateLink(Data running) {
  final value = running['url'];
  if (value is! String || running['kind'] != _web) return null;
  final match = RegExp(r'^http://127\.0\.0\.1:([1-9][0-9]{3,4})/#[0-9a-f]{64}$')
      .firstMatch(value);
  if (match == null || match.end != value.length) return null;
  final port = int.parse(match[1]!);
  return port >= 1024 && port <= 65535 ? value : null;
}

class _RunDialog extends StatefulWidget {
  const _RunDialog(this.call, this.selection, this.dirty, this.onActive);
  final Request call;
  final _Selection? selection;
  final bool dirty;
  final ValueChanged<bool> onActive;

  @override
  State<_RunDialog> createState() => _RunState();
}

class _RunState extends State<_RunDialog> {
  Timer? poll;
  Data? review, active;
  String? message;
  bool busy = false, retry = false;
  int sequence = 0;
  String id = '';
  bool get validId =>
      id.length <= 10 &&
      RegExp(r'^(0|[1-9][0-9]*)$').hasMatch(id) &&
      int.parse(id) <= 2147483647;
  String? get parameter => widget.selection?.page?['page_parameter'] as String?;

  @override
  void initState() {
    super.initState();
    request({'op': 'runstatus'});
  }

  @override
  void dispose() {
    poll?.cancel();
    super.dispose();
  }

  Future<void> request(Data action, {bool background = false}) async {
    if (busy) return;
    poll?.cancel();
    final serial = ++sequence;
    final op = action['op'];
    if (!background) {
      setState(() {
        message = null;
        retry = false;
        busy = true;
        review = null;
      });
    }
    try {
      final reply = await widget.call(action);
      if (!mounted || sequence != serial) return;
      if (action.containsKey('surface')) {
        if (reply['kind'] != action['surface'] ||
            reply['approval'] is! String ||
            (reply['approval'] as String).isEmpty ||
            !widget.selection!.matches(reply, action['page_param'])) {
          throw const FormatException(
            'The review does not match this selection. Refresh from disk.',
          );
        }
        review = reply;
      } else if (reply['running'] == false) {
        if (active != null)
          message = op == 'stop' ? 'App stopped.' : 'App closed.';
        active = null;
        widget.onActive(false);
      } else {
        if (reply['running'] != true ||
            reply['id'] is! String ||
            (reply['id'] as String).isEmpty ||
            !const [_desktop, _web, _terminal].contains(reply['kind'])) {
          throw const FormatException(
            'Could not verify the running app. Check its status before trying again.',
          );
        }
        if (background && active?['id'] != reply['id']) {
          throw const FormatException(
            'The running app changed. Check its status again.',
          );
        }
        active = reply;
        widget.onActive(true);
        poll = Timer(
          const Duration(seconds: 2),
          () => request({'op': 'runstatus'}, background: true),
        );
      }
    } catch (error) {
      if (!mounted || sequence != serial) return;
      message = _message(error);
      retry = true;
      // A lost reply can follow a successful launch or stop. Only query status.
      active = null;
    } finally {
      if (mounted && sequence == serial) setState(() => busy = false);
    }
  }

  Widget surface(String kind, String text, IconData icon) =>
      OutlinedButton.icon(
        icon: Icon(icon),
        label: Text(text),
        onPressed: parameter != null && !validId
            ? null
            : () {
                final selected = widget.selection!;
                final value = id;
                id = '';
                request({
                  'op': selected.review,
                  ...selected.fields,
                  'surface': kind,
                  if (parameter != null) 'page_param': value,
                });
              },
      );

  List<Widget> consent(Data info) => [
    Text(
      info['kind'] == _terminal
          ? 'Terminal · Separate Konsole window'
          : info['kind'] == _desktop
          ? 'Desktop window'
          : 'Private browser app',
      style: Theme.of(context).textTheme.titleMedium,
    ),
    if (widget.selection?.browser == true) ...[
      Text(
        info['package'] == ''
            ? 'Entire project'
            : "Package · ${info['package']}",
      ),
      Text(info['review']),
    ] else ...[
      // A read-only SelectableText can expose an empty textbox on web.
      SelectionArea(
        child: Text(
          info['file'] == null
              ? info['target']
              : "${info['file']}  /  ${info['name']}",
        ),
      ),
      if (widget.selection?.location case final String location)
        Text('Opens the saved app at $location. No action is submitted.'),
      if (info['page_context'] case final Data context)
        ...widget.selection!.pageDetails(context),
      if (info['functions'] case final List names)
        Text('Opens ${names.join(', ')}.'),
      if (parameter != null)
        Text("${info['page_template']} · $parameter = ${info['page_param']}"),
      if (info['functions'] == null && info['route'] is String)
        Text("Page ${info['route']}"),
      if (info['libraries'] case final List libraries)
        Text('Imports ${libraries.join(', ')}.'),
      if (info['origin'] case final String origin)
        Text("Defined by $origin (${info['source']})"),
      if (info['types'] case final Map types when types.isNotEmpty)
        Text(types.entries.map((e) => '${e.key} as ${e.value}').join(', ')),
      if (info['unfinished'] case final String warning) _notice(warning),
      Text(
        info['review'] ?? 'Opening imports saved Python, package initializers and dependencies. This can read or change files, use the network or start programs with your permissions.',
      ),
      const Text(
        'Live data may load on open. Submitting runs real code. Stopping cannot undo completed actions.',
      ),
    ],
  ];

  List<Widget> running(Data info) {
    final url = _privateLink(info);
    return [
      Text(
        info['name'] ?? info['target'] ?? 'Local app',
        style: Theme.of(context).textTheme.titleMedium,
      ),
      if (info['file'] case final String file) Text(file),
      if (info['kind'] == _terminal)
        const Text(
          'Terminal launched. Check the Konsole window. Close it to finish.',
        )
      else if (info['kind'] == _desktop)
        const Text('Desktop process started. Check the application window.')
      else if (url == null)
        _notice(
          'The private app address could not be verified. Stop the app and check the installation.',
        )
      else ...[
        const Text(
          'Keep the private address secret. Anyone with the link on this computer can use the app.',
        ),
        Wrap(
          children: [
            if (openAppLink != null)
              FilledButton.icon(
                icon: const Icon(Icons.open_in_new),
                onPressed: () => openAppLink!(url),
                label: const Text('Open app in browser'),
              ),
            _Copy('Copy private link', url),
          ],
        ),
      ],
      const Text(
        'Close this dialog to continue editing. Stop the app here before restarting to pick up changes.',
      ),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final selected = widget.selection;
    final browser = selected?.browser == true;
    return PopScope(
      canPop: !busy,
      child: AlertDialog(
        scrollable: true,
        insetPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 18),
        title: Text(
          active != null
              ? 'Running app'
              : browser
              ? 'Open ${selected!.browserLabel}?'
              : review != null
              ? 'Trust this app?'
              : selected == null
              ? 'App status'
              : 'Run app',
        ),
        content: SizedBox(
          width: 460,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 12,
            children: [
              if (message != null) _notice(message!),
              if (busy)
                const LinearProgressIndicator()
              else if (active != null)
                ...running(active!)
              else if (review != null)
                ...consent(review!)
              else if (!retry)
                if (selected == null)
                  const Text('No app is running.')
                else if (widget.dirty)
                  const Text(
                    'Review and save your changes or undo them before running the saved app.',
                  )
                else ...[
                  Text(
                    browser
                        ? 'Choose where to browse saved modules. Each module needs separate review before it can run.'
                        : 'Choose where to run the saved app on this computer. Review the code and its effects before starting.',
                  ),
                  if (parameter != null) ...[
                    Text("Template ${selected.page!['page']['route']}"),
                    TextField(
                      enableSuggestions: false,
                      autocorrect: false,
                      autofillHints: null,
                      decoration: InputDecoration(
                        labelText: 'Public $parameter',
                        helperText: 'Use a public test ID only. It appears in the launch command.',
                        helperMaxLines: 3,
                        errorText: id.isEmpty || validId ? null : 'Enter 0 to 2147483647 without signs or leading zeros.',
                        errorMaxLines: 3,
                      ),
                      onChanged: (text) => setState(() => id = text),
                    ),
                  ],
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      surface(
                        _desktop,
                        'Desktop',
                        Icons.desktop_windows_outlined,
                      ),
                      surface(_web, 'Browser', Icons.language),
                      if (selected.page != null &&
                          selected.page!['actor'] == null &&
                          parameter == null &&
                          selected.fields['focus_node'] == null)
                        surface(_terminal, 'Terminal', Icons.terminal),
                    ],
                  ),
                ],
            ],
          ),
        ),
        actions: [
          TextButton(
            autofocus: true,
            onPressed: busy ? null : Navigator.of(context).pop,
            child: Text(review == null ? 'Close' : 'Cancel'),
          ),
          if (!busy && retry)
            OutlinedButton(
              onPressed: () => request({'op': 'runstatus'}),
              child: const Text('Check status'),
            ),
          if (!busy && active != null)
            FilledButton(
              onPressed: () {
                if (active != null)
                  request({'op': 'stop', 'id': active!['id']});
              },
              child: const Text('Stop app'),
            ),
          if (!busy && review != null)
            FilledButton(
              onPressed: () {
                if (review != null)
                  request(selected!.start(review!['approval']));
              },
              child: Text(browser ? 'Open picker' : 'Trust and run'),
            ),
        ],
      ),
    );
  }
}
