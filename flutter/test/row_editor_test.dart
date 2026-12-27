import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

const root = {
  'kind': 'column',
  'children': [
    {
      'kind': 'form',
      'id': 'new',
      'title': 'Record',
      'fields': [
        {'name': 'note', 'kind': 'str'},
      ],
    },
    {
      'kind': 'table',
      'id': 'recent',
      'title': 'Recent',
      'columns': ['Entry', 'Quantity', 'Revision'],
      'refresh': 'desk.correct',
      'edit': {
        'id': 'desk.correct',
        'identity': 'entry',
        'revision': 'revision',
        'fields': {'entry': 0, 'new_quantity': 1, 'revision': 2},
      },
    },
    {
      'kind': 'form',
      'id': 'desk.correct',
      'title': 'Correct',
      'button': 'Save quantity',
      'fields': [
        {'name': 'entry', 'kind': 'int'},
        {'name': 'revision', 'kind': 'int'},
        {'name': 'new_quantity', 'kind': 'int'},
      ],
    },
  ],
};

void main() {
  testWidgets(
    'Row selection preserves drafts through conflicts and failed reads',
    (tester) async {
      final requests = <Data>[];
      final pending = Completer<Data>();
      var revision = '1';
      var broken = false;
      Future<Data> request(Data message) async {
        requests.add(message);
        switch (message['action']) {
          case 'open':
            return {'root': root};
          case 'read':
            if (broken) throw StateError('Reader failed');
            return {
              'rows': [
                ['9', revision == '1' ? '2' : '3', revision],
                ['6', '7', '4'],
              ],
            };
          case 'submit':
            if (message['values']['revision'] == '1') {
              return {
                'error': 'Check your submission.',
                'errors': {'revision': 'Review the latest revision.'},
              };
            }
            return pending.future;
        }
        throw StateError('Unknown action');
      }

      Future<void> press(String text) async {
        await tester.ensureVisible(find.text(text));
        await tester.pumpAndSettle();
        await tester.tap(find.text(text));
        await tester.pumpAndSettle();
      }

      TextField last() => tester.widget<TextField>(find.byType(TextField).last);
      await tester.pumpWidget(Application(request: request));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'new draft');
      await press('Edit entry 9');
      expect(find.byType(TextField), findsNWidgets(2));
      expect(last().controller!.text, '2');
      expect(last().focusNode!.hasFocus, isTrue);
      expect(requests.length, 2);
      await tester.enterText(find.byType(TextField).last, '5');
      revision = '2';
      await press('Refresh');
      await press('Edit entry 6');
      await press('Keep draft');
      expect(last().controller!.text, '5');
      await tester.binding.setSurfaceSize(const Size(360, 640));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpAndSettle();
      await press('Save quantity');
      expect(requests.last, {
        'action': 'submit',
        'id': 'desk.correct',
        'values': {'entry': '9', 'revision': '1', 'new_quantity': '5'},
      });
      expect(find.text('Review the latest revision.'), findsOneWidget);
      expect(last().controller!.text, '5');
      await press('Edit entry 9');
      await press('Replace draft');
      expect(last().controller!.text, '3');
      await tester.enterText(find.byType(TextField).last, '8');
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pumpAndSettle();
      expect(requests.last['values'], {
        'entry': '9',
        'revision': '2',
        'new_quantity': '8',
      });
      await press('Edit entry 6');
      expect(find.text('Replace draft'), findsNothing);
      broken = true;
      pending.complete({'result': 'Corrected.'});
      await tester.pumpAndSettle();
      expect(find.text('Corrected.'), findsOneWidget);
      expect(find.textContaining('Could not read entries.'), findsOneWidget);
      expect(last().controller!.text, 'new draft');
      broken = false;
      await press('Refresh');
      expect(requests.where((r) => r['action'] == 'submit').length, 2);
      await press('Edit entry 6');
      expect(last().controller!.text, '7');
      await press('Discard correction');
      expect(find.byType(TextField), findsOneWidget);
      expect(last().controller!.text, 'new draft');
    },
  );
}
