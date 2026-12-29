import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

Widget render(Map<String, dynamic> props) {
  final String code = props['currency'];
  Widget badge(String label) => Semantics(
    label: 'Journal currency',
    child: Align(
      alignment: Alignment.centerLeft,
      child: Chip(label: Text('JOURNAL / $label')),
    ),
  );
  if (!Platform.isAndroid && !Platform.isIOS) return badge(code);
  return FutureBuilder<String?>(
    future: const MethodChannel('hug.surface/ledger-stamp')
        .invokeMethod<String>('currencyName', code),
    builder: (context, result) => badge(result.data ?? code),
  );
}
