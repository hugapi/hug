import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import 'collection_store.dart';
import 'notebook.dart';
import 'story.dart';
import 'feed.dart';
import 'local_service.dart';
import 'widgets.dart' as plugins;

part 'register.dart';
part 'style.dart';
part 'temporal.dart';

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
      case 'register':
      case 'form':
        final action = spec['action'];
        final url = plugins.endpoints[action];
        if (action != null && url == null) {
          throw const FormatException('Unbound native action');
        }
        if (kind == 'register') {
          final String key = spec['key'];
          if (!RegExp(r'^[a-zA-Z0-9_-]+$').hasMatch(key)) {
            throw const FormatException('Invalid storage key');
          }
          return Register(
            spec,
            Uri.parse(url!),
            File('${directory.path}/$key.json'),
            tokens: model["tokens"],
            key: ValueKey(key),
          );
        }
        return PreviewForm(spec, endpoint: url == null ? null : Uri.parse(url));
      case 'feed':
        final url = plugins.feeds[spec['action']];
        if (url == null) throw const FormatException('Unbound native feed');
        return Builder(
          builder: (context) => LiveFeed(
            Uri.parse(url),
            spec['unit'],
            adaptive: spec['scale'] == 'adaptive',
            accent: surfaceAccent(context, model['tokens']),
          ),
        );
      case 'story':
        return StoryReader(
          spec['items'],
          breakpoint: pixels('breakpoint', 760),
          family: model['tokens']['fontFile'] == null ? 'serif' : 'Custom',
        );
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
    final style = SurfaceStyle(tokens);
    final reduced = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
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
        fontFamily: style.fonts.firstOrNull,
        fontFamilyFallback: style.fonts.length > 1
            ? style.fonts.skip(1).toList()
            : null,
      );
      return style.decorate(
        base.copyWith(
          textTheme: base.textTheme.apply(bodyColor: ink, displayColor: ink),
        ),
        reduced,
      );
    }

    return MaterialApp(
      title: model['title'],
      debugShowCheckedModeBanner: false,
      theme: palette(false),
      darkTheme: tokens['darkPaper'] == null ? null : palette(true),
      themeAnimationDuration:
          style.duration(reduced) ?? kThemeAnimationDuration,
      home: Scaffold(
        body: LayoutBuilder(
          builder: (context, box) => SizedBox.expand(
            child: DecoratedBox(
              decoration:
                  tokens['darkPaper'] != null &&
                      MediaQuery.platformBrightnessOf(context) ==
                          Brightness.dark
                  ? const BoxDecoration()
                  : style.backdrop(box.biggest),
              child: SafeArea(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: render(model['root']),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

Color surfaceAccent(BuildContext context, Node tokens) {
  final dark = MediaQuery.platformBrightnessOf(context) == Brightness.dark;
  return color(
    (dark ? tokens['darkAccent'] : null) ?? tokens['accent'] ?? '#4242cc',
  );
}

typedef FormReply = ({String? message, Object? data, int code});

Future<String> postForm(Uri endpoint, Node values) async {
  final reply = await postEntry(endpoint, values);
  return reply.message ?? 'Result: ${jsonEncode(reply.data)}';
}

FormReply? _formStatus(int code) {
  FormReply status(String text) => (message: text, data: null, code: code);
  switch (code) {
    case 400:
    case 422:
      return status('Entry rejected. Check the submitted values.');
    case 401:
      return status('Authentication required. This form sends no credentials.');
    case 403:
      return status('Access denied.');
    case 409:
      return status('Conflict. Refresh before editing again.');
    case 204:
      return status('Submitted.');
  }
  if (code < 200 || code >= 300) {
    throw const FormatException('Unconfirmed response');
  }
  return null;
}

/// One explicit submission. Never follow redirects or retry a write.
Future<FormReply> postEntry(Uri endpoint, Node values) async {
  if (endpoint.scheme == 'hug-local') {
    final reply = await localService.request(endpoint, values);
    if (reply.code == -1 || reply.code == 0) {
      return (
        code: 503,
        data: null,
        message: reply.code == -1
            ? 'Local service busy. Entry not sent. Try again.'
            : 'Local service failed to start. Reopen the app.',
      );
    }
    return _formStatus(reply.code) ??
        (message: null, data: reply.data, code: reply.code);
  }
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
  configureClient(client, endpoint);
  Future<FormReply> send() async {
    final request = await client.postUrl(endpoint);
    request.followRedirects = false;
    request.headers.set(HttpHeaders.acceptEncodingHeader, 'identity');
    request.headers.contentType = ContentType.json;
    request.headers.set(HttpHeaders.acceptHeader, 'application/json');
    request.add(utf8.encode(jsonEncode(values)));
    final response = await request.close();
    final status = _formStatus(response.statusCode);
    if (status != null) return status;
    if (response.headers.contentType?.mimeType != 'application/json') {
      throw const FormatException('Unconfirmed response');
    }
    final bytes = <int>[];
    await for (final chunk in response) {
      if (bytes.length + chunk.length > 65536) {
        throw const FormatException('Response too large');
      }
      bytes.addAll(chunk);
    }
    return (
      message: null,
      data: jsonDecode(utf8.decode(bytes)),
      code: response.statusCode,
    );
  }

  try {
    return await send().timeout(const Duration(seconds: 15));
  } finally {
    client.close(force: true);
  }
}

String? guidance(Node field) {
  final rule = field['bounds'];
  if (rule == null) return null;
  final Node limits = rule['limits'];
  if (field['control'] == 'currency' &&
      limits['ge'] != null &&
      limits['le'] != null) {
    String amount(String key) => formatAmount(BigInt.from(limits[key]), '');
    return "Enter ${amount('ge')} to ${amount('le')}.";
  }
  final prefix = field['control'] == 'currency'
      ? 'In cents, the amount must be'
      : 'Must be';
  return "$prefix ${rule['requirement']}.";
}

Object? fieldValue(Node field, String raw) {
  final value = _parseField(field, raw);
  if (value == null || field['bounds'] == null) return value;
  final n = value is String ? value.runes.length : value as num;
  final Node limits = field['bounds']['limits'];
  for (final entry in limits.entries) {
    final num limit = entry.value;
    final valid = switch (entry.key) {
      'min' || 'ge' => n >= limit,
      'max' || 'le' => n <= limit,
      'gt' => n > limit,
      'lt' => n < limit,
      _ => false,
    };
    if (!valid) throw FormatException('Outside limits. ${guidance(field)!}');
  }
  return value;
}

Object? _parseField(Node field, String raw) {
  if (raw.isEmpty) {
    if (field['nullable'] == true) {
      if (field['type'] == 'str') return '';
      throw const FormatException('Required');
    }
    if (field['required'] == true) throw const FormatException('Required');
    return null;
  }
  final format = _localFormats[field['type']];
  if (format != null && !_validLocal(field['type'], raw)) {
    throw FormatException('Use a valid $format.');
  }
  if (field['type'] == 'choice' && !(field['choices'] as List).contains(raw)) {
    throw const FormatException('Choose a listed option');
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
    this.disabled = false,
  });
  final Node spec;
  final Uri? endpoint;
  final Future<String> Function(Uri, Node) submit;
  final bool disabled;

  @override
  State<PreviewForm> createState() => _FormState();
}

class _FormState extends State<PreviewForm> {
  final form = GlobalKey<FormState>();
  final feedback = GlobalKey();
  final values = <String, dynamic>{};
  final modes = <String, String>{};
  bool pending = false, uncertain = false;
  String status = '';

  void clearFeedback() {
    if (!pending && !uncertain && status.isNotEmpty) {
      setState(() => status = '');
    }
  }

  void savedLocally() {
    form.currentState?.reset();
    setState(() => status = 'Saved on this device.');
  }

  Future<void> send() async {
    final endpoint = widget.endpoint;
    if (pending || widget.disabled || uncertain || endpoint == null) return;
    if (!form.currentState!.validate()) {
      clearFeedback();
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
      message = endpoint.scheme == 'hug-local'
          ? 'Outcome unknown. Check your local records before submitting again.'
          : 'Outcome unknown. Check the server before submitting again.';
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
    if (field['nullable'] != true) return editor(field);
    final String name = field['name'];
    final optional = field['required'] == false;
    final mode = modes[name] ?? (optional ? 'default' : '');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        DropdownButtonFormField<String>(
          key: ValueKey('mode:$name'),
          initialValue: mode,
          isExpanded: true,
          validator: (selected) => selected == '' ? 'Required' : null,
          autovalidateMode: AutovalidateMode.onUserInteractionIfError,
          decoration: InputDecoration(labelText: "${field['label']} mode"),
          items: [
            if (optional)
              DropdownMenuItem(
                value: 'default',
                child: Text(
                  field['numericHint'] == null
                      ? 'Use Python default'
                      : 'Default: ${field["numericHint"]}',
                  overflow: TextOverflow.ellipsis,
                ),
              )
            else
              const DropdownMenuItem(
                value: '',
                child: Text(
                  'Choose how to send',
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            const DropdownMenuItem(value: 'value', child: Text('Enter value')),
            const DropdownMenuItem(value: 'none', child: Text('Send None')),
          ],
          onChanged: pending || widget.disabled
              ? null
              : (next) {
                  if (next != null) setState(() => modes[name] = next);
                },
        ),
        // Keep the draft and selection while removing inactive editors
        // from keyboard traversal, semantics and submission.
        Visibility(
          visible: mode == 'value',
          maintainState: true,
          child: editor(field, mode: mode),
        ),
      ],
    );
  }

  Widget editor(Node field, {String mode = 'value'}) {
    final String label = field['label'], name = field['name'];
    final help = [field['hint'], guidance(field)].whereType<String>().join(' ');
    final hint = help.isEmpty ? null : help;
    final optional = field['required'] == false && field['nullable'] != true;

    String? validate(String? raw) {
      if (mode != 'value') return null;
      try {
        fieldValue(field, raw ?? '');
        return null;
      } on FormatException catch (error) {
        return error.message;
      }
    }

    void save(String? raw) {
      if (mode == 'default') return;
      if (mode == 'none') {
        values[name] = null;
        return;
      }
      final value = fieldValue(field, raw ?? '');
      if (value != null) values[name] = value;
    }

    if (field['control'] == 'select' || field['type'] == 'bool') {
      final List? choices = field['choices'];
      return DropdownButtonFormField<String>(
        isExpanded: true,
        key: ValueKey(name),
        initialValue: '',
        autovalidateMode: AutovalidateMode.onUserInteractionIfError,
        validator: validate,
        onSaved: save,
        decoration: InputDecoration(labelText: label, helperText: hint),
        items: [
          DropdownMenuItem(
            value: '',
            child: Text(
              optional
                  ? 'Use Python default'
                  : choices == null
                  ? 'Choose yes or no'
                  : 'Choose an option',
            ),
          ),
          if (choices != null)
            for (final String option in choices)
              DropdownMenuItem(
                value: option,
                child: Text(option, overflow: TextOverflow.ellipsis),
              )
          else ...[
            DropdownMenuItem(value: 'yes', child: Text('Yes')),
            DropdownMenuItem(value: 'no', child: Text('No')),
          ],
        ],
        onChanged: pending || widget.disabled ? null : (_) {},
      );
    }
    if (_localFormats.containsKey(field['type'])) {
      return _LocalField(
        key: ValueKey(name),
        type: field['type'],
        label: label,
        hint: hint,
        optional: optional,
        locked: pending || widget.disabled || mode != 'value',
        validate: validate,
        save: save,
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
        TextInputFormatter.withFunction(
          (old, next) => pending || widget.disabled ? old : next,
        ),
      ],
      autovalidateMode: AutovalidateMode.onUserInteractionIfError,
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
        errorMaxLines: 6,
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
        onChanged: widget.spec['kind'] == 'register' ? clearFeedback : null,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 18,
          children: [
            for (final field in widget.spec['fields']) input(field),
            if (widget.endpoint case final endpoint?)
              Text(
                endpoint.scheme == 'hug-local'
                    ? 'On this device · ${endpoint.path}'
                    : 'Send to $endpoint',
              ),
            FilledButton(
              onPressed:
                  widget.disabled ||
                      widget.endpoint == null ||
                      pending ||
                      uncertain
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
  final past = <(String, int, int)>[], future = <(String, int, int)>[];
  final typing = Stopwatch();
  String? lastField;
  int current = 0;
  String message = 'Stored on this device';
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
  }

  void save({bool history = true, int? previous, String? field}) {
    final next = jsonEncode(items);
    if (next == saved && !message.startsWith('Could not save')) return;
    final continuing =
        past.isNotEmpty &&
        field != null &&
        field == lastField &&
        typing.elapsedMilliseconds < 800;
    lastField = field;
    typing
      ..reset()
      ..start();
    if (history && !continuing) {
      past.add((saved, previous ?? current, current));
      if (past.length > 60) past.removeAt(0);
      future.clear();
    } else if (continuing && past.last.$1 == next) {
      // Backspacing the entire burst leaves no change to undo.
      past.removeLast();
      lastField = null;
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
        status = 'Could not save. Check storage or retry if busy.';
      } on FormatException {
        status = 'Could not save. Check storage or retry if busy.';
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

  void move(List<(String, int, int)> from, List<(String, int, int)> to) {
    if (from.isEmpty) return;
    lastField = null;
    final (snapshot, selected, reverse) = from.removeLast();
    to.add((saved, reverse, selected));
    current = selected;
    restore(snapshot);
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

  Widget notebook() => Notebook(
    items: items,
    index: current,
    undo: past.isEmpty ? null : () => move(past, future),
    redo: future.isEmpty ? null : () => move(future, past),
    onSelect: (i) => setState(() {
      lastField = null;
      current = i;
    }),
    onEdit: (title, body) {
      final item = items[current];
      final field = item['title'] != title ? 'title' : 'body';
      final value = field == 'title' ? title : body;
      final delta = value.length - (item[field] as String).length;
      items[current] = {'title': title, 'body': body};
      save(field: delta.abs() == 1 ? field : null);
    },
    onAdd: () {
      final previous = current;
      items = [
        {'title': '', 'body': ''},
        ...items,
      ];
      current = 0;
      save(previous: previous);
    },
    onRemove: () {
      final previous = current;
      items = [...items]..removeAt(current);
      if (items.isEmpty) items.add({'title': '', 'body': ''});
      current = current.clamp(0, items.length - 1);
      save(previous: previous);
    },
  );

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
        if (spatial || garden)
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
              if (spatial)
                FilledButton(
                  onPressed: () => editCard(null),
                  child: const Text('Add card'),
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
