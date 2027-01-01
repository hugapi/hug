import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:hug_studio_flutter/visual_preview.dart';

void main() {
  testWidgets(
    'Terminal shares synthetic page content and only selects addresses',
    (t) async {
      String? address;
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: VisualPreview(
              layout: 'single',
              blocks: const [],
              selected: null,
              onSelect: (_) => fail('unexpected'),
              onMove: (_, _) => fail('unexpected'),
              terminalFirst: true,
              layers: const [
                {
                  'scope': 'home',
                  'rules': {
                    'linux+terminal': {'accent': '#ff8800'},
                    'linux+narrow+terminal': {'accent': '#336699'},
                  },
                },
              ],
              terminalSelect: (v) => address = v,
              pageBuilder: (_, _) => const Text('Graphical'),
              terminalRoot: const {
                'kind': 'column',
                '_path': <int>[],
                'children': [
                  {
                    '_path': <int>[0],
                    'kind': 'heading',
                    'text': 'Household Clock',
                  },
                  {
                    '_path': <int>[1],
                    'kind': 'text',
                    'text': 'A long description of fictional journal events',
                  },
                  {
                    '_path': <int>[2],
                    'kind': 'opaque',
                    'properties': {
                      'preview_kind': {'value': 'custom'},
                    },
                  },
                  {
                    '_path': <int>[3],
                    'kind': 'opaque',
                    'properties': {
                      'preview_kind': {'value': 'clock'},
                    },
                  },
                  {
                    '_path': <int>[4],
                    'kind': 'opaque',
                    'properties': {
                      'preview_kind': {'value': 'display'},
                      'key': {'value': 'total'},
                      'refresh_on': {'value': '["buy"]'},
                    },
                  },
                ],
              },
            ),
          ),
        ),
      );
      await t.pumpAndSettle();
      expect(find.text('Graphical'), findsOneWidget);
      expect(find.textContaining('fallback only'), findsOneWidget);
      expect(find.textContaining('12:34:56'), findsOneWidget);
      expect(find.textContaining('total reads after ["buy"]'), findsOneWidget);
      await t.tap(find.text('40×16'));
      await t.pumpAndSettle();
      await t.tap(find.byTooltip('Terminal style sources'));
      await t.pumpAndSettle();
      expect(find.textContaining('Palette 60'), findsOneWidget);
      await t.tap(find.text('Close'));
      await t.pumpAndSettle();
      expect(find.textContaining('1 clipped'), findsOneWidget);
      await t.tap(find.textContaining('Household Clock'));
      await t.pump();
      expect(address, '0.0');
      await t.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      await t.pump();
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pump();
      expect(address, '0.1');
      await t.tap(find.text('80×24'));
      await t.pumpAndSettle();
      await t.tap(find.byTooltip('Terminal style sources'));
      await t.pumpAndSettle();
      expect(find.textContaining('Palette 208'), findsOneWidget);
      await t.tap(find.text('Close'));
      await t.pumpAndSettle();
      expect(find.textContaining('0 clipped'), findsOneWidget);
    },
  );
}
