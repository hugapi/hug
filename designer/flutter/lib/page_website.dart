part of 'pages.dart';

List<Widget> _websiteReview(Data data) {
  final style = data['website'];
  final resources = _names(style?['resources']);
  return [
    if (style == null)
      Text(
        data['delete'] == true
            ? 'Remove the website-only companion file.'
            : 'Reset to the site’s HTML theme.',
      )
    else ...[
      Text("Scope · ${style['scope']}"),
      Text("Selectors · ${_names(style['selectors']).join(', ')}"),
    ],
    Text(
      resources.isEmpty
          ? 'Resource loads · None'
          : 'Resource loads · ${resources.join(', ')}',
    ),
    _heading('Affected HTML pages'),
    for (final page in _items(data['site_routes']))
      Text(
        "${page['name']} · ${page['route']}${page['guarded'] == true ? ' · protected' : ''}",
      ),
    const SizedBox(height: 12),
  ];
}

Future<void> _showWebsite(BuildContext context, Data result) async {
  final link = result['url'];
  if (link is! String ||
      !RegExp(r'^http://127\.0\.0\.1:[1-9][0-9]{0,4}/[a-f0-9]{48}$')
          .hasMatch(link) ||
      Uri.parse(link).port > 65535) {
    throw const FormatException('No verified local HTML preview is available.');
  }
  await showDialog<void>(
    context: context,
    builder: (dialog) => AlertDialog(
      scrollable: true,
      title: const Text('Private HTML preview'),
      content: const Text(
        'Use this link once within 90 seconds on this computer. The preview runs no Python, accepts no input and loads no assets.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(dialog),
          child: const Text('Done'),
        ),
        TextButton(
          onPressed: () async {
            try {
              await Clipboard.setData(ClipboardData(text: link));
              if (dialog.mounted)
                ScaffoldMessenger.of(dialog).showSnackBar(
                  const SnackBar(content: Text('Preview link copied.')),
                );
            } catch (_) {
              if (dialog.mounted)
                ScaffoldMessenger.of(dialog).showSnackBar(
                  const SnackBar(
                    content: Text('Could not copy the preview link.'),
                  ),
                );
            }
          },
          child: const Text('Copy preview link'),
        ),
        if (openAppLink != null)
          FilledButton(
            onPressed: () => openAppLink!(link),
            child: const Text('Open preview'),
          ),
      ],
    ),
  );
}
