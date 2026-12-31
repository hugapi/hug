import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:material_ui/material_ui.dart';

import 'appearance.dart';
import 'controls.dart';
import 'components.dart';
import 'example_author.dart';
import 'explorer.dart';
import 'file_native.dart' if (dart.library.js_interop) 'file_web.dart';
import 'project_picker.dart';
import 'sign_in.dart';
import 'tool_browser.dart';
import 'visual_block.dart';

part 'change_watch.dart';
part 'mounted_image.dart';
part 'row_editor.dart';
part 'site_navigation.dart';

typedef Data = Map<String, dynamic>;
typedef Request = Future<Data> Function(Data);

class Application extends StatelessWidget {
  const Application({super.key, required this.request});
  final Request request;

  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: applicationTheme,
    darkTheme: hugTheme(Brightness.dark),
    home: Scaffold(
      body: SafeArea(child: ApplicationPage(request: request)),
    ),
  );
}

final applicationTheme = hugTheme(Brightness.light);

class ApplicationPage extends StatefulWidget {
  const ApplicationPage({
    super.key,
    required this.request,
    this.refreshOnResume = false,
  });
  final bool refreshOnResume;
  final Request request;
  @override
  State<ApplicationPage> createState() => _PageState();
}

enum _Connection { ready, interrupted, checking, restored }

class _ManualDraft {
  final key = GlobalKey<State<HugForm>>();
  bool pending = false;
  bool review = false;
}

// Only the original table owns requests, pagination and writer events.
// Mirror its current rows by reference within one authorized page.
typedef _LoadedPage = ({Data table, List<dynamic> rows, bool paged});

class _PageState extends State<ApplicationPage> {
  final _snapshots = <String, ValueNotifier<_LoadedPage?>>{};

  void _discardSnapshots() {
    for (final page in _snapshots.values) {
      page.value = null;
    }
  }

  final _manual = <String, _ManualDraft>{};
  final _editors = <String, GlobalKey<_RowEditorState>>{};
  final _drafts = <String, GlobalKey<State<HugForm>>>{};
  String? _access;
  String? _ended;
  bool _canSignOut = false;
  bool _lostPage = false;
  _ChangeWatch? _watch;
  _Connection _connection = _Connection.ready;

  Future<Data> _request(Data message) async {
    if (_ended != null) return {'denied': true};
    if ((message['action'] == 'check_changes' ||
            message['action'] == 'wait_changes') &&
        (_connection == _Connection.interrupted ||
            _connection == _Connection.checking)) {
      return {};
    }
    if (message['action'] == 'submit' &&
        (_connection == _Connection.interrupted ||
            _connection == _Connection.checking)) {
      return {'error': 'Not sent. Check connection before saving again.'};
    }
    final Data response;
    try {
      response = await widget.request({...message, 'access': ?_access});
    } catch (_) {
      if (mounted &&
          (message['action'] == 'navigate' || message['action'] == 'back')) {
        // A session check cannot recover which page the worker selected.
        setState(() => _lostPage = true);
      } else if (message['action'] != 'wait_changes' &&
          mounted &&
          _canSignOut &&
          _ended == null) {
        setState(() => _connection = _Connection.interrupted);
      }
      rethrow;
    }
    if (_ended != null) return {'denied': true};
    if (response['denied'] == true && mounted) {
      setState(() {
        _watch?.close();
        _discardSnapshots();
        _ended = 'Access ended. Check the outcome of any pending action before reopening.';
        _access = null;
        _model = Future.value({});
      });
    }
    return response;
  }

  Future<void> _checkConnection() async {
    if (_connection != _Connection.interrupted || _ended != null) return;
    setState(() => _connection = _Connection.checking);
    try {
      final result = await _request({'action': 'check_session'});
      if (!mounted || _ended != null || _connection != _Connection.checking) {
        return;
      }
      setState(() {
        _connection = result['connected'] == true
            ? _Connection.restored
            : _Connection.interrupted;
      });
    } catch (_) {
      // _request has already restored the paused state. Never resend.
    }
  }

  Widget _connectionNotice() {
    if (_lostPage || _connection == _Connection.ready) {
      return const SizedBox.shrink();
    }
    final connected = _connection == _Connection.restored;
    final checking = _connection == _Connection.checking;
    return Material(
      color: Theme.of(context).colorScheme.surfaceContainerHigh,
      child: SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        child: Wrap(
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 12,
          children: [
            Semantics(
              liveRegion: true,
              child: Text(
                connected
                    ? 'Connected. Refresh and check any earlier save before submitting again.'
                    : 'Connection interrupted. Data may be stale. Keep this tab open for your draft. Nothing is queued.',
              ),
            ),
            if (connected)
              TextButton(
                onPressed: () =>
                    setState(() => _connection = _Connection.ready),
                child: const Text('Dismiss'),
              )
            else
              OutlinedButton(
                onPressed: checking ? null : _checkConnection,
                child: Text(checking ? 'Checking…' : 'Check connection'),
              ),
          ],
        ),
      ),
    );
  }

  Future<void> _authenticate(String value) async {
    final result = await widget.request({
      'action': 'sign_in',
      'authorization': value,
    });
    if (!mounted) return;
    if (result['full'] == true) throw const SignInFull();
    if (result['access'] is! String || result['root'] is! Data) {
      throw StateError('Denied');
    }
    setState(() {
      _access = result['access'];
      _canSignOut = result['can_sign_out'] == true;
      if (_canSignOut && result['wait_changes'] == true) {
        _watch = _ChangeWatch(_request);
      }
      final nav = result['navigation'];
      _model = Future.value(
        nav is Data && nav['protected'] == true
            ? {'root': result['root'], 'navigation': nav}
            : _index({'root': result['root']}),
      );
    });
  }

  Future<void> _signOut() async {
    final access = _access;
    if (access == null) return;
    setState(() {
      _access = null;
      _watch?.close();
      _discardSnapshots();
      _ended = 'Signing out…';
      _model = Future.value({});
    });
    var confirmed = false;
    try {
      final reply = await widget.request({
        'action': 'sign_out',
        'access': access,
      });
      confirmed = reply['signed_out'] == true;
    } catch (_) {
      // Never restore the prior view after an unconfirmed sign out.
    }
    if (mounted) {
      setState(() {
        _ended = confirmed
            ? 'Signed out. Check any pending changes before submitting again.'
            : 'Could not confirm sign out. Stop the local server to end all sessions.';
      });
    }
  }

  late Future<Data> _model = widget.request({'action': 'open'}).then(_index);
  Data _index(Data data) {
    final forms = <String, int>{};
    final requested = <String>{};
    final manual = <String>{};
    final linked = <String>{};
    void indexEditors(Data node, {bool independent = true}) {
      independent =
          independent && node['kind'] != 'tabs' && node['kind'] != 'sidebar';
      if (node['kind'] == 'table') {
        if (node['snapshot_source'] == true &&
            node['automatic'] == true &&
            node['prefill'] == null) {
          _snapshots[node['id']] = ValueNotifier(null);
        }
        linked.addAll((node['refresh'] as String? ?? '').split(' '));
        if (node['invalidate'] case final String writer) linked.add(writer);
      }
      if (node case {'kind': 'form', 'id': final String id}) {
        forms[id] = (forms[id] ?? 0) + 1;
      }
      if (node case {
        'kind': 'table',
        'automatic': true,
        'prefill': {'target': final String target},
      }) {
        requested.add(target);
      }
      if (node['edit'] case final Data edit) {
        _editors[edit['id']] = GlobalKey<_RowEditorState>();
      }
      if (node['kind'] == 'tool' && node['visual_block'] == true) {
        final control = node['control'];
        if (control is Data) {
          indexEditors(control, independent: independent);
          // Eligibility comes from the checked live module. A target override
          // alone cannot opt a form in, and never changes its event edges.
          if (independent &&
              node['manual_visibility'] == true &&
              control['kind'] == 'form' &&
              control['confirmation'] == null &&
              control['focus_on_success'] == null &&
              control['destructive'] != true &&
              (control['clear_on_success'] as List? ?? []).isEmpty &&
              !(control['fields'] as List? ?? []).any(
                (f) => f['reference'] == true,
              )) {
            manual.add(control['id']);
          }
        }
      }
      for (final child in node['children'] ?? const []) {
        indexEditors(child, independent: independent);
      }
    }

    if (data['root'] case final Data root) indexEditors(root);
    // Only a unique, independent form can receive a local draft. Row editors
    // manage their own identity and revision, and are never prefill targets.
    _drafts.clear();
    for (final id in requested) {
      if (forms[id] == 1 && !_editors.containsKey(id)) {
        _drafts[id] = GlobalKey<State<HugForm>>();
      }
    }
    _manual.clear();
    for (final id in manual) {
      if (forms[id] == 1 &&
          !_editors.containsKey(id) &&
          !requested.contains(id) &&
          !linked.contains(id)) {
        _manual[id] = _ManualDraft();
      }
    }
    return data;
  }

  HugPrefill? _prefill(Data node) {
    if (node case {
      'automatic': true,
      'prefill': {'target': final String id, 'fields': final Data fields},
    }) {
      final form = _drafts[id];
      if (form != null &&
          fields.isNotEmpty &&
          fields.values.every((name) => name is String)) {
        return (form: form, fields: Map<String, String>.unmodifiable(fields));
      }
    }
    return null;
  }

  final _events = StreamController<String>.broadcast();

  @override
  void dispose() {
    _watch?.close();
    for (final page in _snapshots.values) {
      page.dispose();
    }
    _events.close();
    super.dispose();
  }

  Widget _node(Data node, double width) => HugVisualBlock(
    node: node,
    spacing: context.findAncestorStateOfType<_SiteState>()?.spacing,
    render: _control,
    parkManual: _manual.isEmpty
        ? null
        : (tool) {
            final control = tool['control'] as Data;
            final draft = _manual[control['id']];
            if (draft == null || draft.pending || draft.review) return null;
            // A never-shown field must not be initialized or steal launch focus.
            if (draft.key.currentState == null) return const SizedBox.shrink();
            // A keyed field can keep primary focus when moved below ExcludeFocus.
            // Drop just that parked focus, never a new choice in another tool.
            WidgetsBinding.instance.addPostFrameCallback((_) {
              final focus = FocusManager.instance.primaryFocus;
              if (mounted &&
                  focus != null &&
                  !focus.canRequestFocus &&
                  focus.context
                          ?.findAncestorWidgetOfExactType<HugForm>()
                          ?.key ==
                      draft.key) {
                focus.unfocus();
              }
            });
            return _control(control);
          },
  );

  Widget _control(Data node) {
    switch (node['kind']) {
      case 'tool':
        final control = node['control'];
        if (node['visual_block'] == true && control is Data) {
          if (control['kind'] == 'form' || control['kind'] == 'table') {
            final child = _control(control);
            final draft = _manual[control['id']];
            if (node['_keepVisible'] != true ||
                draft == null ||
                draft.pending) {
              return child;
            }
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                child,
                TextButton(
                  onPressed: () {
                    if (!draft.pending) setState(() => draft.review = false);
                  },
                  child: const Text('Hide form and keep draft'),
                ),
              ],
            );
          }
        }
        return const Text('Unsupported component.');
      case 'image':
        return _MountedImage(node);
      case 'link':
        return _PageLink(link: node);
      case 'form':
        Future<Data> lookup(String field, String query, String? page) =>
            _request({
              'action': 'lookup',
              'id': node['id'],
              'field': field,
              'query': query,
              'page': ?page,
            });

        final draft = _manual[node['id']];
        Future<Data> submit(Data values) async {
          if (draft != null) setState(() => draft.pending = true);
          try {
            final answer = await _request({
              'action': 'submit',
              'id': node['id'],
              'values': values,
            });
            if (answer.containsKey('result') && mounted) {
              _events.add(node['id']);
            }
            return answer;
          } finally {
            // Do not let a breakpoint hide an in-flight action, its result,
            // or an uncertain failure. Keep either outcome until dismissed.
            if (mounted && draft != null) {
              setState(() {
                draft.pending = false;
                draft.review = true;
              });
            }
          }
        }

        final editor = _editors[node['id']];
        return _panel(
          editor == null
              ? HugForm(
                  key:
                      draft?.key ?? _drafts[node['id']] ?? ValueKey(node['id']),
                  form: node,
                  submit: submit,
                  lookup: lookup,
                  chooseFile: chooseFile,
                )
              : _RowEditor(
                  key: editor,
                  form: node,
                  submit: submit,
                  lookup: lookup,
                ),
        );
      case 'snapshot':
        final page = _snapshots[node['source']];
        if (page == null || node['view'] is! String) {
          return const Text('Snapshot unavailable.');
        }
        return _panel(
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                node['label'] ?? 'Snapshot · ${node['title']}',
                style: Theme.of(context).textTheme.titleLarge,
              ),
              ValueListenableBuilder(
                valueListenable: page,
                builder: (context, current, _) {
                  if (current == null) {
                    return const Text(
                      'No snapshot available. Open or refresh the source.',
                    );
                  }
                  return HugRecords(
                    snapshotView: node['view'],
                    columns: current.table['columns'],
                    rows: current.rows,
                    fieldNames: current.table['field_names'],
                    presentation: current.table['presentation'],
                    paged: current.paged,
                    inert: true,
                  );
                },
              ),
            ],
          ),
        );
      case 'table':
        return _panel(
          _Recent(
            snapshot: _snapshots[node['id']],
            editor: _editors[node['edit']?['id']],
            prefill: _prefill(node),
            node: node,
            request: _request,
            events: _events.stream,
            refreshOnResume: widget.refreshOnResume,
            watch: _watch,
            offerRefreshOnReturn:
                (_canSignOut ||
                    context
                            .findAncestorStateOfType<_SiteState>()
                            ?.widget
                            .guarded ==
                        true) &&
                !widget.refreshOnResume &&
                node['every'] == null,
          ),
        );
      default:
        return const Text('Unsupported component.');
    }
  }

  Widget _panel(Widget child) => Card(
    margin: EdgeInsets.zero,
    child: Padding(padding: const EdgeInsets.all(20), child: child),
  );

  @override
  Widget build(BuildContext context) => FutureBuilder<Data>(
    future: _model,
    builder: (context, snapshot) {
      if (_ended case final message?) {
        return Center(child: Semantics(liveRegion: true, child: Text(message)));
      }
      if (snapshot.data?['sign_in'] case final String route) {
        return SignIn(route: route, authenticate: _authenticate);
      }
      if (snapshot.data?['explorer'] case final Data inventory) {
        return LibraryExplorer(inventory: inventory, request: widget.request);
      }
      if (!kIsWeb && snapshot.data?['example_author'] is Data) {
        return ExampleAuthor(
          initial: snapshot.data!['example_author'],
          request: widget.request,
        );
      }
      if (snapshot.data?['project'] case final Data project) {
        return ProjectPicker(
          initial: project,
          request: widget.request,
          opened: (response) => setState(() {
            _model = Future.value(_index(response));
          }),
        );
      }
      if (snapshot.hasError ||
          snapshot.data?['root'] == null && snapshot.hasData) {
        return const Center(
          child: Text(
            'Cannot open this session. Close the app and open it again.',
          ),
        );
      }
      if (!snapshot.hasData) {
        return const Center(child: CircularProgressIndicator());
      }
      final root = snapshot.data!['root'] as Data;
      if (root['kind'] == 'components') {
        return HugView(root: root, request: widget.request);
      }
      if (snapshot.data?['navigation'] case final Data navigation) {
        final guarded = _access != null;
        if (guarded != (navigation['protected'] == true)) {
          return const Center(
            child: Text('Cannot open this page. Reopen the app.'),
          );
        }
        final view = _Site(
          initial: root,
          navigation: navigation,
          guarded: guarded,
          request: guarded ? _request : widget.request,
          refreshOnResume: widget.refreshOnResume,
        );
        if (!guarded || !_canSignOut) return view;
        return _withConnection(
          Column(
            children: [
              _logoutButton(),
              Expanded(child: view),
            ],
          ),
        );
      }
      final site = context.findAncestorStateOfType<_SiteState>();
      Widget styled(Widget child) {
        final layers = root['appearance'] as List?;
        if (layers == null || layers.isEmpty) return child;
        return HugAppearance(
          layers: layers,
          child: site == null
              ? child
              : Builder(
                  builder: (context) => Theme(
                    data: hugSiteTheme(context, site._style),
                    child: child,
                  ),
                ),
        );
      }

      if (root['kind'] == 'sidebar') {
        return styled(
          ToolBrowser(
            tools: (root['children'] as List).cast<Data>(),
            render: _node,
          ),
        );
      }
      final page = SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 24),
        child: Center(
          child: ConstrainedBox(
            constraints: BoxConstraints(
              maxWidth: root['kind'] == 'form' ? 600 : 1040,
            ),
            child: LayoutBuilder(
              builder: (context, box) {
                final content = _node(root, box.maxWidth);
                if (!_canSignOut) return content;
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [_logoutButton(), content],
                );
              },
            ),
          ),
        ),
      );
      if (!_canSignOut) return styled(page);
      // Keep the page mounted while the notice changes, including any row
      // revision and unsent form values. Never store private drafts on disk.
      return styled(_withConnection(page));
    },
  );

  Widget _logoutButton() => Align(
    alignment: AlignmentDirectional.centerEnd,
    child: TextButton.icon(
      onPressed: _signOut,
      icon: const Icon(Icons.logout),
      label: const Text('Sign out'),
    ),
  );

  Widget _withConnection(Widget page) => LayoutBuilder(
    builder: (context, box) => Column(
      children: [
        ConstrainedBox(
          constraints: BoxConstraints(maxHeight: box.maxHeight * .45),
          child: _connectionNotice(),
        ),
        Expanded(child: page),
      ],
    ),
  );
}

class _Recent extends StatefulWidget {
  const _Recent({
    required this.snapshot,
    required this.editor,
    required this.prefill,
    required this.node,
    required this.request,
    required this.events,
    required this.refreshOnResume,
    required this.watch,
    required this.offerRefreshOnReturn,
  });
  final ValueNotifier<_LoadedPage?>? snapshot;
  final GlobalKey<_RowEditorState>? editor;
  final HugPrefill? prefill;
  final Data node;
  final Request request;
  final Stream<String> events;
  final bool refreshOnResume;
  final _ChangeWatch? watch;
  final bool offerRefreshOnReturn;
  @override
  State<_Recent> createState() => _RecentState();
}

class _RecentState extends State<_Recent> {
  late final List<Data> _filters = (widget.node['filters'] as List? ?? const [])
      .cast<Data>();
  late final _draft = <String, String>{
    for (final field in _filters) field['name']: field['default'],
  };
  // Reads, including polls and linked refreshes, use only applied selections.
  late Map<String, String> _active = Map.of(_draft);
  List<dynamic>? _rows;
  bool _error = false;
  String? _page;
  String? _next;
  int _navigation = 0;
  int _generation = 0;
  bool _visible = false;
  bool _stale = false;
  bool _checking = false;
  bool _watching = false;
  String? _notice;
  bool get _peers => widget.node['check_changes'] == true;
  late final StreamSubscription<String> _subscription;
  Timer? _poll;
  AppLifecycleListener? _lifecycle;

  @override
  void initState() {
    super.initState();
    if (_peers) {
      _lifecycle = AppLifecycleListener(onResume: _checkChanges);
    } else if (widget.refreshOnResume) {
      _lifecycle = AppLifecycleListener(onResume: _automatic);
    }
    final writers =
        (widget.node['refresh'] as String?)?.split(' ') ?? const <String>[];
    _subscription = widget.events.listen((writer) {
      if (writer == widget.node['invalidate']) {
        // Keep the last snapshot. A reply already in flight predates the
        // write and cannot clear this notice, even if it arrives later.
        _invalidate();
        return;
      }
      if (!writers.contains(writer)) return;
      // Generated history puts new entries first. Authored tables keep their page.
      if (widget.node['automatic'] == true) {
        _go(null);
      } else {
        _load();
      }
    });
    final seconds = widget.node['every'] as int?;
    if (seconds != null) {
      _poll = Timer.periodic(Duration(seconds: seconds), (_) => _automatic());
    }
  }

  void _pauseWatch() {
    setState(() {
      _watching = false;
      _notice = 'Live notices paused. Check for changes before continuing.';
    });
  }

  void _invalidate() {
    setState(() {
      _generation++;
      _stale = true;
      widget.snapshot?.value = null;
      _notice = null;
    });
    widget.watch?.update(this);
  }

  Future<void> _checkChanges() async {
    if (!_visible || _checking) return;
    final generation = _generation;
    setState(() {
      _checking = true;
      _notice = null;
    });
    try {
      final reply = await widget.request({
        'action': 'check_changes',
        'id': widget.node['id'],
      });
      if (!mounted || generation != _generation) return;
      if (reply['stale'] == true) {
        _invalidate();
      } else if (!_stale && reply['stale'] == false) {
        setState(() => _notice = 'No changes reported by other tabs.');
      }
    } catch (_) {
      // The page handles loss of connection. Never read or replay a write.
    } finally {
      if (mounted) setState(() => _checking = false);
    }
  }

  void _automatic() {
    if (!_stale) _load();
  }

  void _go(String? page) {
    setState(() {
      // A fast reply may replace the rows before the loading frame is drawn.
      // Retire page-local search on navigation, independently of read timing.
      _navigation++;
      _page = page;
      _next = null;
      // Invalidate late replies even if this tab cannot load the next page yet.
      _generation++;
      _rows = null;
      widget.snapshot?.value = null;
      _error = false;
    });
    _load();
  }

  void _setRefreshOnReturn(bool? enabled) {
    setState(() {
      _lifecycle?.dispose();
      _lifecycle = enabled == true
          ? AppLifecycleListener(onResume: _automatic)
          : null;
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final visible = TickerMode.valuesOf(context).enabled;
    if (visible == _visible) return;
    _visible = visible;
    if (_visible) _automatic();
    if (!_visible) widget.watch?.remove(this);
  }

  Future<void> _load() async {
    if (!_visible) return;
    widget.watch?.remove(this);
    final generation = ++_generation;
    List<dynamic>? rows;
    String? next;
    try {
      final response = await widget.request({
        'action': 'read',
        'id': widget.node['id'],
        if (_active.isNotEmpty) 'filters': _active,
        'page': ?_page,
      });
      rows = response['rows'];
      next = response['next'];
    } catch (_) {
      // A failed refresh must never trigger another write.
    }
    if (mounted && generation == _generation) {
      setState(() {
        _rows = rows;
        widget.snapshot?.value = rows == null
            ? null
            : (
                table: widget.node,
                rows: rows,
                paged: _page != null || next != null,
              );
        _notice = null;
        _next = next;
        _error = rows == null;
        if (!_error) _stale = false;
      });
      widget.watch?.update(this);
    }
  }

  @override
  void dispose() {
    _lifecycle?.dispose();
    widget.watch?.remove(this);
    _poll?.cancel();
    _subscription.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final columns = widget.node['columns'] as List;
    final edit = widget.node['edit'] as Data?;
    final title = widget.node['title'] as String;
    final paged = _page != null || _next != null;
    final changed = _draft.keys.any((name) => _draft[name] != _active[name]);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(title, style: Theme.of(context).textTheme.titleLarge),
            ),
            TextButton(onPressed: _load, child: const Text('Refresh')),
          ],
        ),
        if (_stale)
          Semantics(
            liveRegion: true,
            child: const Text('New data available. Refresh to update.'),
          ),
        if (_peers) ...[
          if (widget.watch case final watch?)
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              title: Text(
                'Watch for changes',
                semanticsLabel: 'Watch for changes · $title',
              ),
              subtitle: const Text(
                'Show a notice while this view is open. Refresh to load changes.',
              ),
              value: _watching,
              onChanged: !_watching && (_rows == null || _stale)
                  ? null
                  : (value) {
                      setState(() {
                        _watching = value == true;
                        _notice = null;
                      });
                      watch.update(this);
                    },
            ),
          if (!_stale)
            TextButton(
              onPressed: _checking ? null : _checkChanges,
              child: Text(
                _checking ? 'Checking…' : 'Check for changes',
                semanticsLabel: 'Check for changes · $title',
              ),
            ),
          if (_notice case final notice?)
            Semantics(liveRegion: true, child: Text(notice)),
        ] else if (widget.offerRefreshOnReturn)
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: Text(
              'Refresh on return',
              semanticsLabel: 'Refresh on return · $title',
            ),
            subtitle: const Text('Read this page when the tab regains focus.'),
            value: _lifecycle != null,
            onChanged: _setRefreshOnReturn,
          ),
        for (final filter in _filters)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Semantics(
              container: true,
              child: DropdownButtonFormField<String>(
                decoration: InputDecoration(
                  labelText: '${filter['label']} · $title',
                ),
                initialValue: _draft[filter['name']],
                isExpanded: true,
                items: [
                  for (final choice in filter['choices'])
                    DropdownMenuItem<String>(
                      value: choice,
                      child: Text(choice, overflow: TextOverflow.ellipsis),
                    ),
                ],
                onChanged: (value) {
                  if (value != null) {
                    setState(() => _draft[filter['name']] = value);
                  }
                },
              ),
            ),
          ),
        if (_filters.isNotEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: OutlinedButton(
              onPressed: changed
                  ? () {
                      _active = Map.of(_draft);
                      _go(null);
                    }
                  : null,
              child: Text(
                'Apply filters',
                semanticsLabel: 'Apply filters · $title',
              ),
            ),
          ),
        if (paged)
          Wrap(
            children: [
              if (_page != null)
                TextButton(
                  onPressed: () => _go(null),
                  child: const Text('Newest'),
                ),
              if (_next != null)
                TextButton(
                  onPressed: () => _go(_next),
                  child: const Text('Older'),
                ),
            ],
          ),
        if (_error)
          Text(
            _page == null
                ? 'Could not read entries. Try refreshing.'
                : 'Could not read this page. Refresh or return to Newest.',
          )
        else if (_rows == null)
          _stale ? const SizedBox.shrink() : const LinearProgressIndicator()
        else if (widget.node['automatic'] == true ||
            widget.node['presentation'] != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: HugRecords(
              key: ValueKey(_navigation),
              paged: paged,
              columns: columns,
              rows: _rows!,
              fieldNames: widget.node['field_names'],
              presentation: widget.node['presentation'],
              searchTitle: widget.node['title'],
              prefill: _stale ? null : widget.prefill,
            ),
          )
        else if (_rows!.isEmpty)
          Text(paged ? 'No entries on this page.' : 'No entries yet.')
        else
          for (final row in _rows!) ...[
            HugRecordFields(columns: columns, row: row),
            if (edit != null)
              OutlinedButton.icon(
                icon: const Icon(Icons.edit_outlined),
                onPressed: _stale
                    ? null
                    : () => widget.editor?.currentState?.select(edit, row),
                label: Text(
                  'Edit ${edit['identity']} ${row[edit['fields'][edit['identity']]]}',
                ),
              ),
          ],
      ],
    );
  }
}
