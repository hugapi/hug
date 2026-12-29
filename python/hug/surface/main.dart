import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import 'collection_store.dart';
import 'widgets.dart' as plugins;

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

/// Keep the element tree stable across rotation and window resizing.
/// In particular a pending or unconfirmed write must not become a new form.
class ResponsiveGroup extends StatelessWidget {
  const ResponsiveGroup({
    super.key,
    required this.children,
    required this.gap,
    required this.horizontal,
    required this.breakpoint,
  });
  final List<Widget> children;
  final double gap, breakpoint;
  final bool horizontal;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, size) {
      final row = horizontal && size.maxWidth >= breakpoint;
      return Flex(
        direction: row ? Axis.horizontal : Axis.vertical,
        crossAxisAlignment: row
            ? CrossAxisAlignment.start
            : CrossAxisAlignment.stretch,
        mainAxisSize: row ? MainAxisSize.max : MainAxisSize.min,
        spacing: gap,
        children: [
          for (final child in children)
            Flexible(
              flex: row ? 1 : 0,
              fit: row ? FlexFit.tight : FlexFit.loose,
              child: child,
            ),
        ],
      );
    },
  );
}

class Surface extends StatelessWidget {
  const Surface(this.model, this.directory, {super.key});
  final Node model;
  final Directory directory;
  double pixels(String key, double fallback) =>
      double.tryParse((model['tokens'][key] ?? '').replaceAll('px', '')) ??
      fallback;
  Widget render(Node spec) {
    final kind = spec['kind'];
    switch (kind) {
      case 'column':
      case 'row':
        final children = [for (final item in spec['children']) render(item)];
        final gap = pixels('gap', 12);
        return ResponsiveGroup(
          gap: gap,
          horizontal: kind == 'row',
          breakpoint: pixels('breakpoint', 600),
          children: children,
        );
      case 'extension':
        return plugins.widgets[spec['tag']]?.call(
              Map<String, dynamic>.unmodifiable(spec['props']),
            ) ??
            Text(spec['fallback']);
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
      case 'form':
        final action = spec['action'];
        final url = plugins.endpoints[action];
        if (action != null && url == null) {
          throw const FormatException('Unbound native action');
        }
        return PreviewForm(spec, endpoint: url == null ? null : Uri.parse(url));
      case 'calculation':
        return Calculation(spec);
      case 'board':
      case 'album':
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
    ThemeData palette(bool dark) {
      final paper = color(
        dark ? tokens['darkPaper'] : tokens['paper'] ?? '#fafafa',
      );
      final ink = color(
        dark ? tokens['darkInk'] ?? '#ffffff' : tokens['ink'] ?? '#202020',
      );
      final seed = color(
        (dark ? tokens['darkAccent'] : null) ?? tokens['accent'] ?? '#4242cc',
      );
      final scheme = ColorScheme.fromSeed(
        seedColor: seed,
        brightness: ThemeData.estimateBrightnessForColor(paper),
      ).copyWith(surface: paper, onSurface: ink);
      final base = ThemeData(
        colorScheme: scheme,
        scaffoldBackgroundColor: paper,
        fontFamily: tokens['fontFile'] != null ? 'Custom' : null,
      );
      return base.copyWith(
        textTheme: base.textTheme.apply(bodyColor: ink, displayColor: ink),
      );
    }

    return MaterialApp(
      title: model['title'],
      debugShowCheckedModeBanner: false,
      theme: palette(false),
      darkTheme: tokens['darkPaper'] == null ? null : palette(true),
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

/// One explicit submission. Never follow redirects or retry a write.
Future<String> postForm(Uri endpoint, Node values) async {
  final client = HttpClient()
    ..connectionTimeout = const Duration(seconds: 8)
    ..autoUncompress = false;
  Future<String> send() async {
    final request = await client.postUrl(endpoint);
    request.followRedirects = false;
    request.headers.contentType = ContentType.json;
    request.headers.set(HttpHeaders.acceptHeader, 'application/json');
    request.add(utf8.encode(jsonEncode(values)));
    final response = await request.close();
    switch (response.statusCode) {
      case 400:
      case 422:
        return 'Entry rejected. Check the submitted values.';
      case 401:
        return 'Authentication required. This form sends no credentials.';
      case 403:
        return 'Access denied.';
      case 409:
        return 'Conflict. Refresh before editing again.';
      case 204:
        return 'Submitted.';
    }
    if (response.statusCode < 200 ||
        response.statusCode >= 300 ||
        response.headers.contentType?.mimeType != 'application/json') {
      throw const FormatException('Unconfirmed response');
    }
    final bytes = <int>[];
    await for (final chunk in response) {
      if (bytes.length + chunk.length > 65536) {
        throw const FormatException('Response too large');
      }
      bytes.addAll(chunk);
    }
    return 'Result: ${jsonEncode(jsonDecode(utf8.decode(bytes)))}';
  }

  try {
    return await send().timeout(const Duration(seconds: 15));
  } finally {
    client.close(force: true);
  }
}

Object? fieldValue(Node field, String raw) {
  if (raw.isEmpty) {
    if (field['required'] == true) throw const FormatException('Required');
    return null;
  }
  if (field['type'] == 'bool') return raw == 'yes';
  if (field['type'] == 'float') {
    final number = double.tryParse(raw);
    if (number == null || !number.isFinite) {
      throw const FormatException('Enter a finite number');
    }
    return number;
  }
  if (field['type'] != 'int') return raw;
  if (field['control'] == 'currency') {
    final amount = RegExp(r'^(-?)([0-9]+)(?:\.([0-9]{1,2}))?$').firstMatch(raw);
    if (amount == null) {
      throw const FormatException('Use up to two decimal places');
    }
    raw = '${amount[1]}${amount[2]}${(amount[3] ?? "").padRight(2, "0")}';
  }
  final number = int.tryParse(raw, radix: 10);
  if (number == null ||
      number < -9007199254740991 ||
      number > 9007199254740991) {
    throw const FormatException(
      'Enter a whole number within the supported range',
    );
  }
  return number;
}

/// A disconnected form stays editable and cannot submit.
class PreviewForm extends StatefulWidget {
  const PreviewForm(
    this.spec, {
    super.key,
    this.endpoint,
    this.submit = postForm,
  });
  final Node spec;
  final Uri? endpoint;
  final Future<String> Function(Uri, Node) submit;

  @override
  State<PreviewForm> createState() => _FormState();
}

class _FormState extends State<PreviewForm> {
  final form = GlobalKey<FormState>();
  final feedback = GlobalKey();
  final values = <String, dynamic>{};
  bool pending = false, uncertain = false;
  String status = '';

  Future<void> send() async {
    final endpoint = widget.endpoint;
    if (pending ||
        uncertain ||
        endpoint == null ||
        !form.currentState!.validate()) {
      return;
    }
    values.clear();
    form.currentState!.save();
    setState(() {
      pending = true;
      status = 'Checking…';
    });
    String message;
    try {
      message = await widget.submit(endpoint, Node.unmodifiable(values));
    } catch (_) {
      uncertain = true;
      message = 'Outcome unknown. Check the server before submitting again.';
    }
    if (!mounted) return;
    setState(() {
      pending = false;
      status = message;
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final target = feedback.currentContext;
      if (mounted && target != null) {
        Scrollable.ensureVisible(
          target,
          alignmentPolicy: ScrollPositionAlignmentPolicy.keepVisibleAtEnd,
          duration: MediaQuery.disableAnimationsOf(target)
              ? Duration.zero
              : const Duration(milliseconds: 150),
        );
      }
    });
  }

  Widget input(Node field) {
    final String label = field['label'], name = field['name'];
    final String? hint = field['hint'];
    final optional = field['required'] == false;

    String? validate(String? raw) {
      try {
        fieldValue(field, raw ?? '');
        return null;
      } on FormatException catch (error) {
        return error.message;
      }
    }

    void save(String? raw) {
      final value = fieldValue(field, raw ?? '');
      if (value != null) values[name] = value;
    }

    if (field['type'] == 'bool') {
      return DropdownButtonFormField<String>(
        key: ValueKey(name),
        initialValue: '',
        validator: validate,
        onSaved: save,
        decoration: InputDecoration(labelText: label, helperText: hint),
        items: [
          DropdownMenuItem(
            value: '',
            child: Text(optional ? 'Use Python default' : 'Choose yes or no'),
          ),
          DropdownMenuItem(value: 'yes', child: Text('Yes')),
          DropdownMenuItem(value: 'no', child: Text('No')),
        ],
        onChanged: pending ? null : (_) {},
      );
    }
    final rows = field['control'] == 'textarea'
        ? (field['rows'] as int? ?? 4)
        : 1;
    final numeric = field['type'] == 'int' || field['type'] == 'float';
    return TextFormField(
      key: ValueKey(name),
      maxLines: rows,
      // Switching to readOnly dismisses and reopens Android's keyboard,
      // which can move feedback back under the keyboard after a fast reply.
      inputFormatters: [
        TextInputFormatter.withFunction((old, next) => pending ? old : next),
      ],
      validator: validate,
      onSaved: save,
      keyboardType: numeric
          ? TextInputType.numberWithOptions(
              signed: true,
              decimal:
                  field['type'] == 'float' || field['control'] == 'currency',
            )
          : null,
      decoration: InputDecoration(
        labelText: label,
        helperText: hint,
        helperMaxLines: 4,
        border: const OutlineInputBorder(),
        hintText: optional
            ? (field['numericHint'] == null
                  ? 'Use Python default'
                  : 'Default: ${field['numericHint']}')
            : null,
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.topLeft,
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 600),
      child: Form(
        key: form,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 18,
          children: [
            for (final field in widget.spec['fields']) input(field),
            if (widget.endpoint != null) Text('Send to ${widget.endpoint}'),
            FilledButton(
              onPressed: widget.endpoint == null || pending || uncertain
                  ? null
                  : send,
              child: Text(widget.spec['button']),
            ),
            if (widget.endpoint == null)
              const Text('Preview only. No action connected.'),
            if (status.isNotEmpty)
              Padding(
                key: feedback,
                padding: const EdgeInsets.only(bottom: 8),
                child: Semantics(liveRegion: true, child: Text(status)),
              ),
            if (uncertain)
              OutlinedButton(
                onPressed: () => setState(() {
                  uncertain = false;
                  status = '';
                }),
                child: const Text('I checked the outcome'),
              ),
          ],
        ),
      ),
    ),
  );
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
  late final store = CollectionStore(widget.file);
  bool unreadable = false, conflict = false;
  int revision = 0;
  Future<void> pending = Future.value();

  @override
  void initState() {
    super.initState();
    open();
  }

  void open() {
    try {
      items = store.open(widget.spec['kind'], widget.spec['items']);
      saved = jsonEncode(items);
      showItems();
      unreadable = false;
    } on FormatException {
      unreadable = true;
    } on FileSystemException {
      unreadable = true;
    }
  }

  void restore(String value) {
    items = jsonDecode(value);
    showItems();
  }

  void showItems() {
    current = items.isEmpty ? 0 : current.clamp(0, items.length - 1);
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
    if (next == saved && !message.startsWith('Could not save')) return;
    if (history) {
      past.add(saved);
      if (past.length > 60) past.removeAt(0);
      future.clear();
    }
    saved = next;
    final ticket = ++revision;
    setState(() {
      if (!conflict) message = 'Saving…';
    });
    // Skip intermediate drafts waiting behind a slow write. Only the latest
    // confirmed revision can report success, even if undo repeats a value.
    pending = pending.then((_) async {
      if (ticket != revision || conflict) return;
      String status;
      try {
        await store.commit(next);
        status = 'Saved on this device';
      } on CollectionChanged {
        conflict = true;
        status = 'Changed in another window. Edits here are unsaved.';
      } on FileSystemException {
        status = 'Could not save. Check storage.';
      } on FormatException {
        status = 'Could not save. Check storage.';
      }
      if (mounted && (conflict || ticket == revision)) {
        setState(() => message = status);
      }
    });
  }

  Future<void> reviewDraft() async {
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Unsaved copy'),
        content: SingleChildScrollView(
          child: SelectableText(
            const JsonEncoder.withIndent('  ').convert(items),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Close'),
          ),
        ],
      ),
    );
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
    if (unreadable) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'Cannot open local data. The original file has not been changed.',
          ),
          Text(
            'Check access or restore a compatible backup of ${widget.file.uri.pathSegments.last}.',
          ),
          FilledButton(
            onPressed: () => setState(open),
            child: const Text('Retry opening'),
          ),
        ],
      );
    }
    final spatial = widget.spec['kind'] == 'board';
    final garden = widget.spec['kind'] == 'album';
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
            if (!garden)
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
        if (spatial)
          board()
        else if (garden) ...[
          for (final plant in items) ...[
            ClipRRect(
              borderRadius: BorderRadius.circular(24),
              child: Image.asset(
                plant['photo'],
                height: 280,
                fit: BoxFit.cover,
                semanticLabel: plant['title'],
              ),
            ),
            const SizedBox(height: 16),
            Text(
              plant['title'],
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            Text('Next care · ${plant["date"]}'),
            Wrap(
              children: [
                TextButton(
                  onPressed: () async {
                    final date = await showDatePicker(
                      context: context,
                      initialDate: DateTime.parse(plant['date']),
                      firstDate: DateTime(1900),
                      lastDate: DateTime(2200),
                    );
                    if (date != null && mounted) {
                      plant['date'] = date.toIso8601String().substring(0, 10);
                      save();
                    }
                  },
                  child: const Text('Reschedule'),
                ),
                FilledButton(
                  onPressed: () {
                    final today = DateTime.now();
                    plant['date'] = DateTime(
                      today.year,
                      today.month,
                      today.day + 7,
                    ).toIso8601String().substring(0, 10);
                    save();
                  },
                  child: const Text('Cared for · +7 days'),
                ),
              ],
            ),
            const SizedBox(height: 24),
          ],
        ] else
          notebook(),
        Semantics(liveRegion: true, child: Text(message)),
        if (conflict || message.startsWith('Could not save'))
          Wrap(
            children: [
              if (!conflict)
                TextButton(
                  onPressed: () => save(history: false),
                  child: const Text('Retry save'),
                ),
              TextButton(
                onPressed: reviewDraft,
                child: const Text('View unsaved copy'),
              ),
            ],
          ),
        if (conflict)
          const Text(
            'Copy your changes before closing. Reopen to load the saved version.',
          ),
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

class Calculation extends StatefulWidget {
  const Calculation(this.spec, {super.key});
  final Node spec;
  @override
  State<Calculation> createState() => _CalculationState();
}

class _CalculationState extends State<Calculation> {
  Node get inputs => widget.spec['inputs'];
  final values = <String, int>{};
  int read(dynamic expression) {
    if (expression is int) return expression;
    if (expression is String) {
      return values[expression] ?? inputs[expression]['initial'];
    }
    final left = read(expression[1]), right = read(expression[2]);
    return switch (expression[0]) {
      '+' => left + right,
      '-' => left - right,
      '*' => left * right,
      _ => throw const FormatException('Unknown operation'),
    };
  }

  @override
  Widget build(BuildContext context) {
    final Node outputs = widget.spec['outputs'];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          header: true,
          child: Text(
            widget.spec['title'],
            style: Theme.of(context).textTheme.headlineSmall,
          ),
        ),
        for (final entry in inputs.entries) ...[
          Text('${entry.value["label"]} · ${read(entry.key)}'),
          MergeSemantics(
            child: Semantics(
              label: entry.value['label'],
              child: Slider(
                semanticFormatterCallback: (value) => value.round().toString(),
                value: read(entry.key).toDouble(),
                min: entry.value['min'].toDouble(),
                max: entry.value['max'].toDouble(),
                divisions: entry.value['max'] - entry.value['min'],
                onChanged: (v) => setState(() => values[entry.key] = v.round()),
              ),
            ),
          ),
        ],
        for (final entry in outputs.entries)
          Semantics(
            liveRegion: true,
            child: Text('${entry.key} · ${read(entry.value)}'),
          ),
        TextButton(
          onPressed: () => setState(values.clear),
          child: const Text('Reset inputs'),
        ),
      ],
    );
  }
}
