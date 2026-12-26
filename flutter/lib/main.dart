import 'dart:async';

import 'package:flutter/semantics.dart';
import 'package:material_ui/material_ui.dart';

import 'controls.dart';
import 'pipe.dart' if (dart.library.js_interop) 'browser.dart' as bridge;

typedef Data = Map<String, dynamic>;
typedef Request = Future<Data> Function(Data);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  // Retain semantics for the full window lifetime, including the first form.
  final semantics = SemanticsBinding.instance.ensureSemantics();
  AppLifecycleListener(onDetach: semantics.dispose);
  runApp(Application(request: bridge.request));
}

class Application extends StatelessWidget {
  const Application({super.key, required this.request});
  final Request request;

  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF225E98)),
      scaffoldBackgroundColor: const Color(0xFFF3F7FC),
      inputDecorationTheme: const InputDecorationTheme(
        border: OutlineInputBorder(),
      ),
    ),
    home: Scaffold(
      body: SafeArea(child: _Page(request: request)),
    ),
  );
}

class _Page extends StatefulWidget {
  const _Page({required this.request});
  final Request request;
  @override
  State<_Page> createState() => _PageState();
}

class _PageState extends State<_Page> {
  late final _model = widget.request({'action': 'open'});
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
        return _panel(
          HugForm(
            key: ValueKey(node['id']),
            form: node,
            submit: (values) async {
              final answer = await widget.request({
                'action': 'submit',
                'id': node['id'],
                'values': values,
              });
              if (answer.containsKey('result') && mounted) {
                _events.add(node['id']);
              }
              return answer;
            },
          ),
        );
      case 'table':
        return _panel(
          _Recent(node: node, request: widget.request, events: _events.stream),
        );
      default:
        return const Text('Unsupported component.');
    }
  }

  Widget _panel(Widget child) => Card(
    margin: EdgeInsets.zero,
    color: Colors.white,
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
    required this.node,
    required this.request,
    required this.events,
  });
  final Data node;
  final Request request;
  final Stream<String> events;
  @override
  State<_Recent> createState() => _RecentState();
}

class _RecentState extends State<_Recent> {
  List<dynamic>? _rows;
  bool _error = false;
  int _generation = 0;
  late final StreamSubscription<String> _subscription;
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    _subscription = widget.events
        .where((id) => id == widget.node['refresh'])
        .listen((_) => _load());
    final seconds = widget.node['every'] as int?;
    if (seconds != null) {
      _poll = Timer.periodic(Duration(seconds: seconds), (_) => _load());
    }
    _load();
  }

  Future<void> _load() async {
    final generation = ++_generation;
    List<dynamic>? rows;
    try {
      rows = (await widget.request({
        'action': 'read',
        'id': widget.node['id'],
      }))['rows'];
    } catch (_) {
      // A failed refresh must never trigger another write.
    }
    if (mounted && generation == _generation) {
      setState(() {
        _rows = rows;
        _error = rows == null;
      });
    }
  }

  @override
  void dispose() {
    _poll?.cancel();
    _subscription.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final columns = widget.node['columns'] as List;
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
        if (_error)
          const Text('Could not read entries. Try refreshing.')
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
          ],
      ],
    );
  }
}
