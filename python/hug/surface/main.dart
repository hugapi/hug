import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

typedef Node = Map<String, dynamic>;

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final Node model = jsonDecode(await rootBundle.loadString('surface.json'));
  if (model['version'] != 'hug.surface/1') {
    throw const FormatException('Unsupported document');
  }
  final env = Platform.environment;
  final String? path;
  if (Platform.isAndroid) {
    path = await const MethodChannel('hug.surface/storage')
        .invokeMethod<String>('directory');
  } else if (Platform.isWindows) {
    path = env['LOCALAPPDATA'];
  } else if (Platform.isIOS || Platform.isMacOS) {
    path = '${env["HOME"]}/Library/Application Support';
  } else {
    path = env['XDG_DATA_HOME'] ?? '${env["HOME"]}/.local/share';
  }
  if (path == null) throw StateError('Missing private storage');
  final directory = await Directory('$path/hug/${model["name"]}')
      .create(recursive: true);
  runApp(Surface(model, directory));
}

Color color(String hex) => Color(int.parse('ff${hex.substring(1)}', radix: 16));

class Surface extends StatelessWidget {
  const Surface(this.model, this.directory, {super.key});
  final Node model;
  final Directory directory;
  Widget render(Node spec) {
    final kind = spec['kind'];
    switch (kind) {
      case 'column':
      case 'row':
        final children = [for (final item in spec['children']) render(item)];
        return kind == 'row'
            ? Wrap(spacing: 12, children: children)
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 12,
                children: children,
              );
      case 'extension':
        return Text(spec['fallback']);
      case 'heading':
        return Semantics(
          header: true,
          child: Text(
            spec['value'],
            style: const TextStyle(
              fontSize: 40,
              letterSpacing: -1.5,
              fontWeight: FontWeight.w700,
            ),
          ),
        );
      case 'text':
        return Text(
          spec['value'],
          style: const TextStyle(fontWeight: FontWeight.w600, letterSpacing: 2),
        );
      case 'board':
      case 'notebook':
        final key = spec['key'];
        if (!RegExp(r'^[a-zA-Z0-9_-]+$').hasMatch(key)) {
          throw const FormatException('Invalid storage key');
        }
        return Collection(
          spec,
          File('${directory.path}/$key.json'),
          key: ValueKey(key),
        );
      default:
        throw FormatException('Unsupported native component $kind');
    }
  }

  @override
  Widget build(BuildContext context) {
    final tokens = model['tokens'];
    return MaterialApp(
      title: model['title'],
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorSchemeSeed: color(tokens['accent'] ?? '#4242cc'),
        scaffoldBackgroundColor: color(tokens['paper'] ?? '#fafafa'),
      ),
      home: Scaffold(
        body: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: render(model['root']),
          ),
        ),
      ),
    );
  }
}

class Collection extends StatefulWidget {
  const Collection(this.spec, this.file, {super.key});
  final Node spec;
  final File file;
  @override
  State<Collection> createState() => _CollectionState();
}

class _CollectionState extends State<Collection> {
  late List items;
  late String saved;
  final past = <String>[], future = <String>[];
  final title = TextEditingController(), body = TextEditingController();
  int current = 0;
  String filter = '';
  String message = 'Stored on this device';
  bool reading = false;
  int? raised;
  Future<void> pending = Future.value();
  @override
  void initState() {
    super.initState();
    saved = widget.file.existsSync()
        ? widget.file.readAsStringSync()
        : jsonEncode(widget.spec['items']);
    restore(saved);
  }

  void restore(String value) {
    items = jsonDecode(value);
    current = current.clamp(0, items.length - 1);
    if (widget.spec['kind'] == 'notebook') select(current);
  }

  void select(int i) {
    current = i;
    reading = false;
    title.text = items[i]['title'];
    body.text = items[i]['body'];
  }

  @override
  void dispose() {
    title.dispose();
    body.dispose();
    super.dispose();
  }

  void save({bool history = true}) {
    final next = jsonEncode(items);
    if (next == saved) return;
    if (history) {
      past.add(saved);
      if (past.length > 60) past.removeAt(0);
      future.clear();
    }
    saved = next;
    setState(() => message = 'Saving…');
    final file = widget.file;
    pending = pending.then((_) async {
      try {
        final tmp = await File('${file.path}.new')
            .writeAsString(next, flush: true);
        await tmp.rename(file.path);
        if (mounted && next == saved) {
          setState(() => message = 'Saved on this device');
        }
      } on FileSystemException {
        if (mounted) setState(() => message = 'Could not save. Check storage.');
      }
    });
  }

  void move(List<String> from, List<String> to) {
    to.add(saved);
    restore(from.removeLast());
    save(history: false);
  }

  Widget board() {
    return SizedBox(
      height: 480,
      child: LayoutBuilder(
        builder: (context, bounds) {
          final width = (bounds.maxWidth * .47).clamp(110.0, 210.0);
          final dx = bounds.maxWidth - width, dy = bounds.maxHeight - 132;
          Widget card(int i) {
            final item = items[i];
            void shift(Offset delta) {
              setState(() {
                raised = i;
                item['x'] = (item['x'] + 100 * delta.dx / dx).clamp(0, 100);
                item['y'] = (item['y'] + 100 * delta.dy / dy).clamp(0, 100);
              });
            }

            return Positioned(
              key: ValueKey(i),
              left: item['x'] * dx / 100,
              top: item['y'] * dy / 100,
              width: width,
              height: 132,
              child: CallbackShortcuts(
                bindings: {
                  for (final pair in {
                    LogicalKeyboardKey.arrowLeft: const Offset(-6, 0),
                    LogicalKeyboardKey.arrowRight: const Offset(6, 0),
                    LogicalKeyboardKey.arrowUp: const Offset(0, -6),
                    LogicalKeyboardKey.arrowDown: const Offset(0, 6),
                  }.entries)
                    SingleActivator(pair.key): () {
                      shift(pair.value);
                      save();
                    },
                },
                child: GestureDetector(
                  onPanUpdate: (e) => shift(e.delta),
                  onPanEnd: (_) => save(),
                  onPanCancel: () => setState(() => restore(saved)),
                  child: TextButton(
                    style: TextButton.styleFrom(
                      backgroundColor: const [
                        Color(0xffffef9d),
                        Color(0xffd2c7ff),
                        Color(0xffbbebce),
                      ][i % 3],
                      foregroundColor: Colors.black,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(10),
                      ),
                      padding: const EdgeInsets.all(12),
                    ),
                    onPressed: () => editCard(i),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          item['title'],
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontWeight: FontWeight.bold),
                        ),
                        const SizedBox(height: 6),
                        Expanded(
                          child: Text(
                            item['detail'],
                            overflow: TextOverflow.fade,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            );
          }

          return Stack(
            children: [
              const Positioned.fill(child: CustomPaint(painter: BoardPaper())),
              for (var i = 0; i < items.length; i++)
                if (i != raised) card(i),
              if (raised != null && raised! < items.length) card(raised!),
            ],
          );
        },
      ),
    );
  }

  Future<void> editCard(int? index) async {
    var value = index == null ? '' : items[index]['title'] as String;
    final result = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Card title'),
        content: TextFormField(
          initialValue: value,
          autofocus: true,
          onChanged: (v) => value = v,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, value.trim()),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    if (!mounted || result == null || result.isEmpty) return;
    if (index == null) {
      items.add({'title': result, 'detail': '', 'x': 32, 'y': 28});
    } else {
      items[index]['title'] = result;
    }
    save();
  }

  Widget notebook() {
    void edit(String _) {
      items[current] = {'title': title.text, 'body': body.text};
      save();
    }

    void mark(String token) {
      final range = body.selection;
      if (!range.isValid) return;
      body.value = TextEditingValue(
        text: body.text.replaceRange(
          range.start,
          range.end,
          '$token${range.textInside(body.text)}$token',
        ),
        selection: TextSelection.collapsed(
          offset: range.end + token.length * 2,
        ),
      );
      edit(body.text);
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          decoration: const InputDecoration(
            labelText: 'Search notes',
            prefixIcon: Icon(Icons.search),
          ),
          onChanged: (v) => setState(() => filter = v.toLowerCase()),
        ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(
            children: [
              for (var i = 0; i < items.length; i++)
                if ('${items[i]["title"]} ${items[i]["body"]}'
                    .toLowerCase()
                    .contains(filter))
                  ChoiceChip(
                    label: Text(
                      items[i]['title'] == '' ? 'Untitled' : items[i]['title'],
                    ),
                    selected: i == current,
                    onSelected: (_) => setState(() => select(i)),
                  ),
            ],
          ),
        ),
        TextField(
          controller: title,
          onChanged: edit,
          decoration: const InputDecoration(labelText: 'Title'),
          style: const TextStyle(fontSize: 24, fontFamily: "serif"),
        ),
        TextButton(
          onPressed: () => setState(() => reading = !reading),
          child: Text(reading ? 'Write' : 'Read'),
        ),
        if (!reading)
          TextField(
            controller: body,
            onChanged: edit,
            decoration: const InputDecoration(labelText: 'Note'),
            minLines: 3,
            maxLines: null,
          ),
        if (!reading)
          Row(
            children: [
              TextButton(
                onPressed: () => mark('**'),
                child: const Text('Bold'),
              ),
              TextButton(
                onPressed: () => mark('_'),
                child: const Text('Italic'),
              ),
            ],
          ),
        if (reading)
          Text.rich(
            TextSpan(
              children: body.text
                  .splitMapJoin(
                    RegExp(r'\*\*[^*]+\*\*|_[^_]+_'),
                    onMatch: (m) => '\u0000${m[0]}\u0000',
                  )
                  .split('\u0000')
                  .map((s) {
                    final bold =
                            s.length > 4 &&
                            s.startsWith('**') &&
                            s.endsWith('**'),
                        italic =
                            s.length > 2 &&
                            s.startsWith('_') &&
                            s.endsWith('_');
                    final n = bold
                        ? 2
                        : italic
                        ? 1
                        : 0;
                    return TextSpan(
                      text: s.substring(n, s.length - n),
                      style: TextStyle(
                        fontSize: 18,
                        fontWeight: bold ? FontWeight.bold : null,
                        fontStyle: italic ? FontStyle.italic : null,
                      ),
                    );
                  })
                  .toList(),
            ),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final spatial = widget.spec['kind'] == 'board';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          children: [
            TextButton(
              onPressed: past.isEmpty ? null : () => move(past, future),
              child: const Text('Undo'),
            ),
            TextButton(
              onPressed: future.isEmpty ? null : () => move(future, past),
              child: const Text('Redo'),
            ),
            FilledButton(
              onPressed: spatial
                  ? () => editCard(null)
                  : () {
                      items.insert(0, {'title': '', 'body': ''});
                      select(0);
                      save();
                    },
              child: Text(spatial ? 'Add card' : 'New note'),
            ),
          ],
        ),
        if (spatial)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 12),
            child: Text('Drag to move · Tap to edit · Arrow keys to nudge'),
          ),
        if (spatial) board() else notebook(),
        Semantics(liveRegion: true, child: Text(message)),
      ],
    );
  }
}

class BoardPaper extends CustomPainter {
  const BoardPaper();
  @override
  void paint(Canvas canvas, Size size) {
    final pen = Paint()..color = const Color(0xffc4c6bf);
    for (double x = 8; x < size.width; x += 16) {
      for (double y = 8; y < size.height; y += 16) {
        canvas.drawCircle(Offset(x, y), 1, pen);
      }
    }
    canvas.drawRect(Offset.zero & size, pen..style = PaintingStyle.stroke);
  }

  @override
  bool shouldRepaint(BoardPaper oldDelegate) => false;
}
