import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

Data document({String? ticket, bool saved = false}) => {
  'model': {
    'title': 'Ledger',
    'tokens': {},
    'root': {
      'kind': 'column',
      'children': [
        {'kind': 'row', 'key': 'stats', 'children': []},
        {
          'kind': 'form',
          'children': [],
          'fields': [
            {
              'label': 'Copies',
              'control': 'number',
              'nullable': true,
              'required': false,
              'bounds': {'requirement': 'at least 1'},
            },
          ],
        },
      ],
    },
  },
  'style': {
    'layout': 'column',
    'tokens': {if (ticket != null) 'paper': '#102d36'},
  },
  'inherited': {'stats': 'row'},
  'inheritedTokens': {},
  'fieldDefaults': {
    'stats.notes': {'label': 'Notes', 'control': 'text'},
  },
  'tokenNames': ['paper'],
  'ticket': ticket,
  'diff': ticket == null ? '' : '+paper',
  'warning': '',
  'undo': saved,
};
void main() {
  testWidgets('Repair keeps a fresh order after reset', (tester) async {
    Data? reviewed;
    await tester.pumpWidget(
      Studio(
        request: (request) async {
          final doc = document()
            ..['childOrders'] = {
              '@root': ['a', 'b', 'c'],
            }
            ..['repair'] = {
              'orders': ['@root'],
              'placements': ['b'],
            }
            ..['placementChoices'] = {
              'groups': ['@root'],
              'parents': {'a': '@root', 'b': '@root', 'c': '@root'},
            };
          doc['style']['placements'] = {
            'b': ['@root', 'removed'],
          };
          doc['style']['orders'] = {
            '@root': ['c', 'a', 'removed'],
          };
          if (request['op'] == 'project')
            return {
              'ok': true,
              'result': {'surface': doc},
            };
          reviewed = request['style'];
          return {
            'ok': true,
            'result': {...doc, 'ticket': 'edit', 'style': reviewed},
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    for (final item in [
      find.text('Reset order'),
      find.byKey(const ValueKey('Move c earlier')),
      find.text('Move between groups'),
      find.text('Review removal of stale moves'),
    ]) {
      await tester.ensureVisible(item);
      await tester.pumpAndSettle();
      await tester.tap(item);
      await tester.pumpAndSettle();
    }
    expect(reviewed?['orders'], {
      '@root': ['a', 'c', 'b'],
    });
    expect(reviewed?['placements'], isEmpty);
  });

  testWidgets('Review a group move without a write or per-key request', (
    tester,
  ) async {
    final calls = <Data>[];
    await tester.pumpWidget(
      Studio(
        request: (request) async {
          final doc = document()
            ..['placementChoices'] = {
              'groups': ['@root', 'stats'],
              'parents': {'stats': '@root', 'entry': '@root'},
            };
          if (request['op'] == 'project')
            return {
              'ok': true,
              'result': {'surface': doc},
            };
          calls.add(request);
          doc['style']['groups'] = {'journal': 'row'};
          return {
            'ok': true,
            'result': {...doc, 'ticket': 'edit', 'diff': '+placements'},
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    Future<void> choose(String text) async {
      final widget = find.text(text).last;
      await tester.ensureVisible(widget);
      await tester.pumpAndSettle();
      await tester.tap(widget);
      await tester.pumpAndSettle();
    }

    await choose("Move between groups");
    await choose("Component to move");
    await choose("entry · Root");
    expect(FocusManager.instance.primaryFocus?.debugLabel, "group:component");
    await choose("Destination group");
    await choose("New row");
    expect(FocusManager.instance.primaryFocus?.debugLabel, "group:destination");
    final input = find.widgetWithText(TextFormField, "New group key");
    await tester.ensureVisible(input);
    await tester.enterText(input, "journal");
    await tester.pumpAndSettle();
    expect(calls, isEmpty);
    await choose("Review move");
    expect(calls.single['op'], 'surface_move');
    expect(calls.single['move'], ['entry', 'journal', 'row']);
    expect(find.text('+placements'), findsOneWidget);
    expect(FocusManager.instance.primaryFocus?.debugLabel, 'group:component');
  });
  testWidgets('Keyboard movement updates the proposed order and keeps focus', (
    tester,
  ) async {
    Data? reviewed;
    await tester.pumpWidget(
      Studio(
        request: (request) async {
          final doc = document()
            ..['childOrders'] = {
              '@root': ['entry', 'stats'],
            };
          if (request['op'] == 'project')
            return {
              'ok': true,
              'result': {'surface': doc},
            };
          reviewed = request['style'];
          return {
            'ok': true,
            'result': {...doc, 'ticket': 'edit', 'style': reviewed},
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    final button = find.byKey(const ValueKey('Move stats earlier'));
    expect(find.bySemanticsLabel('Move stats earlier'), findsOneWidget);
    await tester.ensureVisible(button);
    tester.widget<IconButton>(button).focusNode!.requestFocus();
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.text('1 · stats'), findsOneWidget);
    expect(
      tester
          .widget<IconButton>(find.byKey(const ValueKey('Move stats later')))
          .focusNode!
          .hasFocus,
      isTrue,
    );
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyS);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(reviewed?['orders'], {
      '@root': ['stats', 'entry'],
    });
  });

  for (final id in ['layout:', 'layout:stats']) {
    testWidgets('Retain $id focus across selection and async review', (
      tester,
    ) async {
      Data? reviewed;
      await tester.pumpWidget(
        Studio(
          request: (request) async {
            if (request['op'] == 'project')
              return {
                'ok': true,
                'result': {'surface': document()},
              };
            reviewed = request['style'];
            await Future<void>.delayed(const Duration(milliseconds: 20));
            return {
              'ok': true,
              'result': {...document(ticket: 'edit'), 'style': reviewed},
            };
          },
        ),
      );
      await tester.pumpAndSettle();
      final focus = tester
          .widget<DropdownButton<String>>(
            find.descendant(
              of: find.byKey(ValueKey(id)),
              matching: find.byType(DropdownButton<String>),
            ),
          )
          .focusNode!;
      for (var i = 0; i < 8 && !focus.hasFocus; i++) {
        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pumpAndSettle();
      }
      expect(focus.hasFocus, isTrue);
      for (final key in [
        LogicalKeyboardKey.enter,
        LogicalKeyboardKey.arrowDown,
        LogicalKeyboardKey.enter,
      ]) {
        await tester.sendKeyEvent(key);
        await tester.pumpAndSettle();
      }
      expect(focus.hasFocus, isTrue);
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyS);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pumpAndSettle();
      expect(focus.hasFocus, isTrue);
      expect(reviewed?['layout'], id == 'layout:' ? 'row' : 'column');
      if (id == 'layout:stats')
        expect(reviewed?['layouts'], {'stats': 'column'});
    });
  }
  testWidgets('Field overrides use stable names and preserve the binding', (
    tester,
  ) async {
    Data? review;
    await tester.pumpWidget(
      Studio(
        request: (request) async {
          if (request['op'] == 'project')
            return {
              'ok': true,
              'result': {'surface': document()},
            };
          review = request['style'];
          return {
            'ok': true,
            'result': {...document(ticket: 'edit'), 'style': review},
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const ValueKey('field:stats.notes:label')),
      'Paper stock',
    );
    await tester.tap(find.byKey(const ValueKey('field:stats.notes:control')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Text area').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Review changes'));
    await tester.pumpAndSettle();
    expect(review?['fields'], {
      'stats.notes': {'label': 'Paper stock', 'control': 'textarea'},
    });
  });
  testWidgets('Review with keyboard, invalidate, save and undo', (
    tester,
  ) async {
    final calls = <String>[];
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
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save'));
    expect(calls, ['project', 'surface_review']);
    for (final label in ['Review changes', 'Save', 'Review undo', 'Save']) {
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }
    expect(calls.skip(2), [
      'surface_review',
      'surface_save',
      'surface_undo',
      'surface_save',
    ]);
  });
  testWidgets('Discard refreshes visible fields and redo requires review', (
    tester,
  ) async {
    final calls = <String>[];
    await tester.pumpWidget(
      Studio(
        request: (data) async {
          calls.add(data['op']);
          final original = {...document(), 'redo': true};
          return {
            'ok': true,
            'result': switch (data['op']) {
              'project' => {'surface': original},
              'surface_redo' => document(ticket: 'redo'),
              'surface_save' => document(saved: true),
              _ => original,
            },
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    final input = find.byKey(const ValueKey('paper'));
    await tester.enterText(input, '#ff0000');
    await tester.pumpAndSettle();
    expect(
      find.text('Copies · number · default, value or None · at least 1'),
      findsOneWidget,
    );
    await tester.tap(find.text('Review redo'));
    expect(calls, ['project']);
    await tester.tap(find.text('Discard draft'));
    await tester.pumpAndSettle();
    expect(find.text('#ff0000'), findsNothing);
    await tester.tap(find.text('Review redo'));
    await tester.pumpAndSettle();
    expect(find.text('+paper'), findsOneWidget);
    expect(calls, ['project', 'surface_reset', 'surface_redo']);
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(calls.last, 'surface_save');
  });
}
