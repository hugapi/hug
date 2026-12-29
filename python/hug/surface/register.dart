part of 'main.dart';

/// Format integer hundredths without rounding the underlying values.
String formatAmount(BigInt cents, String currency) {
  final digits = cents.abs().toString().padLeft(3, '0');
  final split = digits.length - 2;
  final whole = StringBuffer();
  for (var i = 0; i < split; i++) {
    if (i > 0 && (split - i) % 3 == 0) whole.write(',');
    whole.write(digits[i]);
  }
  final sign = cents.isNegative ? '-' : '';
  final prefix = currency == 'USD' ? r'$' : '$currency ';
  return '$sign$prefix$whole.${digits.substring(split)}';
}

class Register extends StatefulWidget {
  const Register(
    this.spec,
    this.endpoint,
    this.file, {
    required this.tokens,
    super.key,
    this.post = postEntry,
  });
  final Node spec, tokens;
  final Uri endpoint;
  final File file;
  final Future<FormReply> Function(Uri, Node) post;
  @override
  State<Register> createState() => _RegisterState();
}

class _RegisterState extends State<Register> {
  CollectionStore? store;
  List rows = [];
  final undo = <List>[], redo = <List>[];
  Node? preview;
  bool busy = false;
  String filter = '';
  String? blocked;

  @override
  void initState() {
    super.initState();
    final spec = widget.spec;
    if (spec['persist'] != true) {
      rows = spec['items'];
      return;
    }
    store = CollectionStore(widget.file);
    try {
      rows = store!.open('register', spec['items']);
    } on Exception {
      blocked =
          'Cannot open this journal. Check the saved file before editing.';
    }
  }

  Future<bool> save(
    List next,
    List<List> history, {
    List<List>? reverse,
  }) async {
    try {
      if (store != null) await store!.commit(jsonEncode(next));
    } on Exception {
      if (mounted) {
        setState(() {
          blocked = 'Journal changed or unavailable. Reopen before editing. Changes were not saved.';
        });
      }
      return false;
    }
    if (!mounted) return false;
    setState(() {
      history.add(rows);
      if (history.length > 50) history.removeAt(0);
      if (reverse == null) {
        redo.clear();
      } else {
        reverse.removeLast();
      }
      rows = next;
    });
    return true;
  }

  Future<void> restore(List<List> source, List<List> target) async {
    if (busy || source.isEmpty || blocked != null) return;
    setState(() => busy = true);
    await save(source.last, target, reverse: source);
    if (mounted) setState(() => busy = false);
  }

  Future<String> record(Uri uri, Node values) async {
    if (busy || blocked != null) return 'Journal unavailable.';
    setState(() {
      busy = true;
      if (validTransaction(values)) preview = values;
    });
    try {
      final reply = await widget.post(uri, values);
      if (reply.code >= 400) return reply.message!;
      final row = reply.data;
      if ((reply.code != 200 && reply.code != 201) || !validTransaction(row)) {
        throw const FormatException('Expected one confirmed transaction');
      }
      if (!mounted) return 'Journal closed.';
      if (!await save([row, ...rows], undo)) {
        return 'Server accepted the entry. Local save failed.';
      }
      return store == null
          ? 'Added for this session.'
          : 'Saved on this device.';
    } finally {
      if (mounted) {
        setState(() {
          preview = null;
          busy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final accent = surfaceAccent(context, widget.tokens);
    final currency = widget.spec['currency'] as String? ?? 'USD';
    final pending = preview;
    final visible = [?pending, ...rows]
        .where((r) => (r['label'] as String).toLowerCase().contains(filter))
        .toList();
    var total = BigInt.zero, peak = 1;
    for (final row in visible) {
      final cents = row['cents'] as int;
      total += BigInt.from(cents);
      if (cents.abs() > peak) peak = cents.abs();
    }
    Widget transaction(dynamic row) {
      final cents = row['cents'] as int;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 6,
        children: [
          Row(
            children: [
              Expanded(child: Text(row['label'])),
              const SizedBox(width: 8),
              Flexible(
                child: Text(
                  formatAmount(BigInt.from(cents), currency),
                  textAlign: TextAlign.end,
                ),
              ),
            ],
          ),
          FractionallySizedBox(
            alignment: Alignment.centerLeft,
            widthFactor: cents.abs() / peak,
            child: Container(
              height: 6,
              color: cents < 0 ? const Color(0xffea996c) : accent,
            ),
          ),
        ],
      );
    }

    final locked = busy || blocked != null;
    return ResponsiveGroup(
      horizontal: true,
      breakpoint: 760,
      gap: 28,
      children: [
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 14,
          children: [
            Text(
              preview != null
                  ? 'PROJECTED TOTAL'
                  : filter.isEmpty
                  ? 'BALANCE'
                  : 'FILTERED TOTAL',
              style: const TextStyle(letterSpacing: 2),
            ),
            Semantics(
              liveRegion: true,
              child: Text(
                formatAmount(total, currency),
                style: TextStyle(
                  color: accent,
                  fontWeight: FontWeight.bold,
                  fontSize: 36,
                ),
              ),
            ),
            TextField(
              decoration: const InputDecoration(
                labelText: 'Filter transactions',
                prefixIcon: Icon(Icons.search),
              ),
              onChanged: (text) => setState(() => filter = text.toLowerCase()),
            ),
            if (visible.isEmpty) const Text('No matching entries'),
            for (final row in visible) transaction(row),
            Wrap(
              children: [
                TextButton(
                  onPressed: locked || undo.isEmpty
                      ? null
                      : () => restore(undo, redo),
                  child: const Text('Undo'),
                ),
                TextButton(
                  onPressed: locked || redo.isEmpty
                      ? null
                      : () => restore(redo, undo),
                  child: const Text('Redo'),
                ),
              ],
            ),
          ],
        ),
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            if (blocked != null)
              Semantics(liveRegion: true, child: Text(blocked!)),
            PreviewForm(
              widget.spec,
              endpoint: widget.endpoint,
              submit: record,
              disabled: blocked != null || busy && preview == null,
            ),
          ],
        ),
      ],
    );
  }
}
