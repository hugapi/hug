import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('a full local server offers a safe retry without details', (
    tester,
  ) async {
    await tester.pumpWidget(
      Application(
        request: (message) async => message['action'] == 'open'
            ? {'sign_in': '/'}
            : {'denied': true, 'full': true},
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'temporary');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Sign out in another tab'), findsOneWidget);
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      isEmpty,
    );
  });

  testWidgets('a delayed denial restores a blank, editable password field', (
    tester,
  ) async {
    final pending = Completer<Data>();
    var attempts = 0;
    await tester.pumpWidget(
      Application(
        request: (message) async {
          if (message['action'] == 'open') return {'sign_in': '/review'};
          attempts++;
          return pending.future;
        },
      ),
    );
    await tester.pumpAndSettle();
    final field = find.byType(TextField);
    final initial = tester.widget<TextField>(field);
    await tester.enterText(field, 'rejected');
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(initial.controller!.text, isEmpty);
    expect(field, findsNothing);
    await tester.tap(find.text('Checking access…'));
    expect(attempts, 1);

    pending.complete({'denied': true});
    await tester.pumpAndSettle();
    final retry = tester.widget<TextField>(field);
    expect(retry.obscureText, isTrue);
    expect(retry.readOnly, isFalse);
    expect(retry.focusNode!.hasFocus, isTrue);
    expect(retry.controller!.text, isEmpty);
    tester.testTextInput.enterText('replacement');
    await tester.pump();
    expect(retry.controller!.text, 'replacement');
    expect(attempts, 1);
  });

  testWidgets(
    'sign-in clears rejected credentials and revocation retires the page',
    (tester) async {
      final calls = <Data>[];
      await tester.pumpWidget(
        Application(
          request: (message) async {
            calls.add(message);
            if (message['action'] == 'open') return {'sign_in': '/review'};
            if (message['authorization'] == 'good') {
              return {
                'access': 'session',
                'root': {
                  'kind': 'form',
                  'title': 'Approve',
                  'id': 'approve',
                  'button': 'Save',
                  'fields': [],
                },
              };
            }
            return {'denied': true};
          },
        ),
      );
      await tester.pumpAndSettle();
      expect(calls, [
        {'action': 'open'},
      ]);
      expect(find.text('Approve'), findsNothing);
      for (final value in ['bad', 'good']) {
        expect(
          tester.widget<TextField>(find.byType(TextField)).obscureText,
          isTrue,
        );
        await tester.enterText(find.byType(TextField), value);
        await tester.tap(find.text('Sign in'));
        await tester.pumpAndSettle();
        expect(find.text(value), findsNothing);
      }
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(calls.length, 4);
      expect(calls.last, {
        'action': 'submit',
        'id': 'approve',
        'values': {},
        'access': 'session',
      });
      expect(find.textContaining('Access ended'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
    },
  );
}
