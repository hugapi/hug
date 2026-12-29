import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('Review with keyboard, invalidate, save and undo', (
    tester,
  ) async {
    final calls = <String>[];
    Data document({String? ticket, bool saved = false}) => {
      'model': {
        'title': 'Ledger',
        'tokens': {},
        'root': {
          'kind': 'column',
          'children': [
            {'kind': 'row', 'key': 'stats', 'children': []},
          ],
        },
      },
      'style': {
        'layout': 'column',
        'tokens': {if (ticket != null) 'paper': '#102d36'},
      },
      'inherited': {'stats': 'row'},
      'inheritedTokens': {},
      'tokenNames': ['paper'],
      'ticket': ticket,
      'diff': ticket == null ? '' : '+paper',
      'warning': '',
      'undo': saved,
    };
    await tester.pumpWidget(
      Studio(
        request: (data) async {
          calls.add(data['op']);
          await Future<void>.delayed(const Duration(milliseconds: 20));
          return {
            'ok': true,
            'result': switch (data['op']) {
              'project' => {'surface': document()},
              'surface_save' => document(saved: true),
              'surface_undo' => document(ticket: 'undo'),
              _ => document(ticket: 'edit'),
            },
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    final input = find.byKey(const ValueKey('paper'));
    await tester.enterText(input, '#102d36');
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyS);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(find.text('+paper'), findsOneWidget);
    expect(
      tester
          .widget<EditableText>(
            find.descendant(of: input, matching: find.byType(EditableText)),
          )
          .focusNode
          .hasFocus,
      isTrue,
    );
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyS);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    await tester.enterText(input, '#ff0000');
    await tester.tap(find.text('Save'));
    expect(calls, ['project', 'surface_review', 'surface_review']);
    for (final label in ['Review changes', 'Save', 'Review undo', 'Save']) {
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }
    expect(calls.skip(3), [
      'surface_review',
      'surface_save',
      'surface_undo',
      'surface_save',
    ]);
  });
}
