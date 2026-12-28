import 'dart:async';

import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  Future<void> tap(WidgetTester tester, String label) async {
    final button = find.text(label).last;
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<void> change(WidgetTester tester, String label, String value) async {
    final field = find.byWidgetPredicate(
      (w) => w is TextField && w.decoration?.labelText == label,
    );
    await tester.ensureVisible(field);
    await tester.enterText(field, value);
    await tester.pumpAndSettle();
  }

  Future<void> history(WidgetTester tester, String label) async {
    await tester.tap(find.byTooltip(label));
    await tester.pumpAndSettle();
  }

  Future<List<Data>> open(WidgetTester tester, {Future<Data>? pending}) async {
    final calls = <Data>[];
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          switch (message['action']) {
            case 'open':
              return {
                'explorer': <String, dynamic>{
                  'module': 'sample',
                  'symbol': 'pack',
                  'workspace': true,
                  'external': true,
                  'modules': [
                    {'name': 'sample', 'kind': 'module'},
                  ],
                },
              };
            case 'describe':
              return {
                'name': 'sample',
                'symbols': [
                  {
                    'name': 'pack',
                    'kind': 'function',
                    'signature': '(size: int = 1) -> bytes',
                    'returns': 'bytes',
                    'parameters': [
                      {
                        'name': 'size',
                        'required': false,
                        'default': '1',
                        'control': 'integer',
                      },
                    ],
                  },
                ],
              };
            case 'adapt':
              if (pending != null) return pending;
              return {
                'review': 'fresh',
                'file': message['filename'],
                'source': '# draft',
              };
            default:
              throw StateError('Unexpected action');
          }
        },
      ),
    );
    await tester.pumpAndSettle();
    await tap(tester, 'Adapt as Python');
    return calls;
  }

  for (final toggle in ['Expose size', 'Expose required inputs only']) {
    testWidgets('Undo and redo $toggle with its JSON selection', (
      tester,
    ) async {
      final calls = await open(tester);
      await tap(tester, 'Parameters and defaults');
      await tap(tester, 'size');
      await tap(tester, toggle);
      expect(find.byType(FilterChip), findsNothing);
      await history(tester, 'Undo last change');
      expect(
        tester.widget<FilterChip>(find.byType(FilterChip)).selected,
        isTrue,
      );
      await history(tester, 'Redo last change');
      expect(find.byType(FilterChip), findsNothing);
      await history(tester, 'Undo last change');
      expect(calls, hasLength(2));
      await tap(tester, 'Preview Python');
      expect(calls.last['json_inputs'], ['size']);
      expect(calls.last['omit'], isEmpty);
      expect(calls.last['required_only'], isFalse);
      expect(find.byTooltip('Undo last change'), findsNothing);
    });
  }

  testWidgets('Group typing, branch after undo and recover a reviewed draft', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final calls = await open(tester);
    await change(tester, 'Filename', 'parcels.py');
    await change(tester, 'Function name', 'lab');
    await change(tester, 'Function name', 'label');
    await history(tester, 'Undo last change');
    expect(find.text('pack'), findsOneWidget);
    expect(find.text('parcels.py'), findsOneWidget);
    await history(tester, 'Redo last change');
    expect(find.text('label'), findsOneWidget);
    await history(tester, 'Undo last change');
    await change(tester, 'Function name', 'pack_size');
    expect(
      tester
          .widget<IconButton>(find.widgetWithIcon(IconButton, Icons.redo))
          .onPressed,
      isNull,
    );
    await tap(tester, 'Preview Python');
    final original = calls.last;
    expect(original['function'], 'pack_size');
    await tap(tester, 'Edit choices');
    await change(tester, 'Filename', 'revised.py');
    await change(tester, 'Function name', 'revised');
    await tap(tester, 'Undo edits');
    expect(find.text('parcels.py'), findsOneWidget);
    expect(find.text('pack_size'), findsOneWidget);
    await history(tester, 'Redo last change');
    expect(find.text('revised.py'), findsOneWidget);
    expect(find.text('revised'), findsOneWidget);
    await history(tester, 'Undo last change');
    expect(calls, hasLength(3));
    await tap(tester, 'Preview Python');
    expect(calls.last, original);
  });

  testWidgets('Lock history during review and recover after refusal', (
    tester,
  ) async {
    final request = Completer<Data>();
    final calls = await open(tester, pending: request.future);
    await tap(tester, 'Generated default');
    await tap(tester, 'Decode ASCII');
    final preview = find.text('Preview Python');
    await tester.ensureVisible(preview);
    await tester.pumpAndSettle();
    await tester.tap(preview);
    await tester.pump();
    expect(
      tester
          .widget<IconButton>(find.widgetWithIcon(IconButton, Icons.undo))
          .onPressed,
      isNull,
    );
    request.complete({'error': 'Declaration changed.'});
    await tester.pumpAndSettle();
    expect(find.text('Declaration changed.'), findsOneWidget);
    await history(tester, 'Undo last change');
    expect(find.text('Declaration changed.'), findsNothing);
    expect(find.text('Generated default'), findsOneWidget);
    await history(tester, 'Redo last change');
    expect(find.text('Decode ASCII'), findsOneWidget);
    expect(calls.map((c) => c['action']), ['open', 'describe', 'adapt']);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    await tap(tester, 'Adapt as Python');
    expect(find.text('Generated default'), findsOneWidget);
    expect(
      tester
          .widget<IconButton>(find.widgetWithIcon(IconButton, Icons.undo))
          .onPressed,
      isNull,
    );
  });
}
