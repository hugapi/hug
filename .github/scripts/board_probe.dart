// Explicitly bound only in the CI fixture, never added to a normal build.
import 'dart:io';

import 'package:flutter/widgets.dart';

bool scheduled = false;

Widget render(Map<String, dynamic> props) {
  final env = Platform.environment;
  final signal = env['HUG_CANVAS_TRIAL'];
  if (!scheduled &&
      signal != null &&
      RegExp(r'^[a-f0-9]{32}$').hasMatch(signal)) {
    scheduled = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final labels = <String>{};
      void visit(Element element) {
        final widget = element.widget;
        if (widget is Text &&
            widget.data != null &&
            element.findRenderObject()?.attached == true) {
          labels.add(widget.data!);
        }
        element.visitChildren(visit);
      }

      WidgetsBinding.instance.rootElement!.visitChildren(visit);
      if (!labels.contains('Add card')) return;
      final initial = labels.contains('Walk the shoreline');
      final saved = labels.contains('Retained card');
      if (initial == saved) return;
      final base = Platform.isWindows
          ? env['LOCALAPPDATA']!
          : Platform.isLinux
          ? env['XDG_DATA_HOME'] ?? '${env["HOME"]}/.local/share'
          : '${env["HOME"]}/Library/Application Support';
      final file = File('$base/hug/canvas/ready-$signal');
      file.createSync(exclusive: true);
      file.writeAsStringSync(
        '${props["version"]}:${initial ? "fixture" : "retained"}',
        flush: true,
      );
    });
  }
  return const SizedBox.shrink();
}
