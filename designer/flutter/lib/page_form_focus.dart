part of 'pages.dart';

bool _supportsFormFocus(Data node) {
  if (node['kind'] != 'form' ||
      node['library_target'] != null ||
      node['preview_inputs'] == null)
    return false;
  final names = _names(node['fields']);
  final inputs = _items(node['preview_inputs']);
  return names.length == inputs.length &&
      names.toSet().length == names.length &&
      inputs.indexed.every((pair) {
        final (index, input) = pair;
        return input['name'] == names[index] && inputKind(input) != null;
      });
}

Iterable<String> _formParts(Data node) sync* {
  for (final name in _names(node['fields'])) {
    yield 'field/$name';
  }
  yield 'action';
  yield 'result';
}

/// One target per placement, even for repeated uses of the same handler.
class _FocusedForm extends StatefulWidget {
  const _FocusedForm({super.key, required this.layer, required this.canvas});
  final _Layer layer;
  final _Canvas canvas;

  @override
  State<_FocusedForm> createState() => _FocusedFormState();
}

class _FocusedFormState extends State<_FocusedForm> {
  String get path => _address(widget.layer.path);
  late String selected = path;
  final anchor = GlobalKey();
  void select(String address) {
    if (!mounted) return;
    setState(() => selected = address);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || address != selected) return;
      if (address == path &&
          widget.canvas.connections?._anchors.containsKey(path) == true)
        return;
      final target = anchor.currentContext;
      if (target == null) return;
      Focus.of(target).requestFocus();
      Scrollable.ensureVisible(target, alignment: 0.25);
    });
  }

  @override
  Widget build(BuildContext context) {
    final choices = {
      path: 'Whole form',
      for (final part in _formParts(widget.layer.node))
        '$path/$part': switch (part) {
          'action' => 'Submit button',
          'result' => 'Result',
          _ => 'Field · ${part.substring(6)}',
        },
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        widget.canvas._form(
          widget.layer,
          wrap: (part, child) {
            final address = '$path/$part';
            return _Placement(
              address: address,
              selected: selected == address,
              onTap: () => select(address),
              child: IgnorePointer(child: child),
            );
          },
        ),
        Wrap(
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Focus(
              skipTraversal: true,
              child: Builder(
                key: anchor,
                builder: (context) {
                  final focused = Focus.of(context).hasPrimaryFocus;
                  return PopupMenuButton<String>(
                    tooltip: 'Choose where Run opens',
                    initialValue: selected,
                    onSelected: select,
                    itemBuilder: (_) => [
                      for (final entry in choices.entries)
                        PopupMenuItem(
                          value: entry.key,
                          child: Text(entry.value),
                        ),
                    ],
                    child: Container(
                      color: focused
                          ? Theme.of(context).colorScheme.primaryContainer
                          : null,
                      padding: const EdgeInsets.all(12),
                      child: Text('Run focus · ${choices[selected]} ▾'),
                    ),
                  );
                },
              ),
            ),
            if (path != "0" || selected != path) widget.canvas.run!(selected),
          ],
        ),
      ],
    );
  }
}
