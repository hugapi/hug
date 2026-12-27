import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'controls.dart';
import 'tool_browser.dart';

part 'row_editor.dart';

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

class _PageState extends State<ApplicationPage> {
  final _editors = <String, GlobalKey<_RowEditorState>>{};
  late final _model = widget.request({'action': 'open'}).then((data) {
    void indexEditors(Data node) {
      if (node['edit'] case final Data edit) {
        _editors[edit['id']] = GlobalKey<_RowEditorState>();
      }
      for (final child in node['children'] ?? const []) {
        indexEditors(child);
      }
    }

    if (data['root'] case final Data root) indexEditors(root);
    return data;
  });
  final _events = StreamController<String>.broadcast();

  @override
  void dispose() {
    _events.close();
    super.dispose();
  }

  Widget _node(Data node, double width) {
    switch (node['kind']) {
      case 'column':
      case 'row':
      case 'grid':
        final children = (node['children'] as List).cast<Data>();
        final across =
            node['kind'] != 'column' && width >= 740 && children.length > 1;
        final size = across ? (width - 20) / 2 : width;
        return Wrap(
          spacing: 20,
          runSpacing: 18,
          children: [
            for (final child in children)
              SizedBox(width: size, child: _node(child, size)),
          ],
        );
      case 'heading':
        return Semantics(
          header: true,
          child: Text(
            node['text'],
            style: Theme.of(context).textTheme.headlineMedium,
          ),
        );
      case 'text':
        return Text(node['text']);
      case 'form':
        Future<Data> submit(Data values) async {
          final answer = await widget.request({
            'action': 'submit',
            'id': node['id'],
            'values': values,
          });
          if (answer.containsKey('result') && mounted) {
            _events.add(node['id']);
          }
          return answer;
        }

        final editor = _editors[node['id']];
        return _panel(
          editor == null
              ? HugForm(key: ValueKey(node['id']), form: node, submit: submit)
              : _RowEditor(key: editor, form: node, submit: submit),
        );
      case 'table':
        return _panel(
          _Recent(
            editor: _editors[node['edit']?['id']],
            node: node,
            request: widget.request,
            events: _events.stream,
            refreshOnResume: widget.refreshOnResume,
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
      if (snapshot.hasError ||
          snapshot.data?['root'] == null && snapshot.hasData) {
        return const Center(
          child: Text('Cannot open this session. Relaunch from the terminal.'),
        );
      }
      if (!snapshot.hasData) {
        return const Center(child: CircularProgressIndicator());
      }
      final root = snapshot.data!['root'] as Data;
      if (root['kind'] == 'sidebar') {
        return ToolBrowser(
          tools: (root['children'] as List).cast<Data>(),
          render: _node,
        );
      }
      return SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 24),
        child: Center(
          child: ConstrainedBox(
            constraints: BoxConstraints(
              maxWidth: root['kind'] == 'form' ? 600 : 1040,
            ),
            child: LayoutBuilder(
              builder: (context, box) => _node(root, box.maxWidth),
            ),
          ),
        ),
      );
    },
  );
}

class _Recent extends StatefulWidget {
  const _Recent({
    required this.editor,
    required this.node,
    required this.request,
    required this.events,
    required this.refreshOnResume,
  });
  final GlobalKey<_RowEditorState>? editor;
  final Data node;
  final Request request;
  final Stream<String> events;
  final bool refreshOnResume;
  @override
  State<_Recent> createState() => _RecentState();
}

class _RecentState extends State<_Recent> {
  List<dynamic>? _rows;
  bool _error = false;
  String? _page;
  String? _next;
  int _generation = 0;
  late final StreamSubscription<String> _subscription;
  Timer? _poll;
  AppLifecycleListener? _lifecycle;

  @override
  void initState() {
    super.initState();
    if (widget.refreshOnResume) {
      _lifecycle = AppLifecycleListener(onResume: _load);
    }
    final writers =
        (widget.node['refresh'] as String?)?.split(' ') ?? const <String>[];
    _subscription = widget.events
        .where(writers.contains)
        .listen((_) => _load());
    final seconds = widget.node['every'] as int?;
    if (seconds != null) {
      _poll = Timer.periodic(Duration(seconds: seconds), (_) => _load());
    }
    _load();
  }

  void _go(String? page) {
    setState(() {
      _page = page;
      _next = null;
      _rows = null;
      _error = false;
    });
    _load();
  }

  Future<void> _load() async {
    final generation = ++_generation;
    List<dynamic>? rows;
    String? next;
    try {
      final response = await widget.request({
        'action': 'read',
        'id': widget.node['id'],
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
        _next = next;
        _error = rows == null;
      });
    }
  }

  @override
  void dispose() {
    _lifecycle?.dispose();
    _poll?.cancel();
    _subscription.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final columns = widget.node['columns'] as List;
    final edit = widget.node['edit'] as Data?;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                widget.node['title'],
                style: Theme.of(context).textTheme.titleLarge,
              ),
            ),
            TextButton(onPressed: _load, child: const Text('Refresh')),
          ],
        ),
        if (_page != null || _next != null)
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
          const LinearProgressIndicator()
        else if (_rows!.isEmpty)
          const Text('No entries yet.')
        else
          for (final row in _rows!) ...[
            const Divider(),
            for (int i = 0; i < columns.length; i++)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 3),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      flex: 1,
                      child: Text(
                        columns[i],
                        style: const TextStyle(fontWeight: FontWeight.bold),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(flex: 3, child: Text(row[i])),
                  ],
                ),
              ),
            if (edit != null)
              OutlinedButton.icon(
                icon: const Icon(Icons.edit_outlined),
                onPressed: () => widget.editor?.currentState?.select(edit, row),
                label: Text(
                  'Edit ${edit['identity']} ${row[edit['fields'][edit['identity']]]}',
                ),
              ),
          ],
      ],
    );
  }
}
