import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart' show FocusManager;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;

void main() {
  testWidgets('F8 reads static panels on demand and recovers after denial', (
    t,
  ) async {
    var reads = 0;
    await t.pumpWidget(
      Studio(
        request: (message) async {
          if (message['op'] == 'project') {
            return {
              'ok': true,
              'result': <String, dynamic>{'targets': []},
            };
          }
          expect(message, {'op': 'extensionpanels'});
          reads++;
          if (reads == 1) return {'ok': false, 'error': 'private detail'};
          return {
            'ok': true,
            'result': <String, dynamic>{
              'warning': false,
              'panels': reads == 2
                  ? [
                      ['community · demo', '<script>plain text</script>'],
                    ]
                  : [],
            },
          };
        },
      ),
    );
    await t.pumpAndSettle();
    expect(reads, 0);
    for (final text in [
      'Some panels are unavailable. Run hug extensions check.',
      '<script>plain text</script>',
      'No extension panels installed.',
    ]) {
      await t.sendKeyEvent(LogicalKeyboardKey.f8);
      await t.pumpAndSettle();
      expect(find.text(text), findsOneWidget);
      if (reads == 2) {
        expect(find.bySemanticsLabel(text), findsOneWidget);
      }
      expect(find.textContaining('private detail'), findsNothing);
      await t.sendKeyEvent(LogicalKeyboardKey.escape);
      await t.pumpAndSettle();
      expect(find.text('Extension panels'), findsNothing);
    }
    expect(reads, 3);
    for (var index = 0; index < 6; index++) {
      await t.sendKeyEvent(LogicalKeyboardKey.tab);
      await t.pumpAndSettle();
      final focus = FocusManager.instance.primaryFocus!;
      expect(focus.rect.width, lessThan(800));
    }
  });
}
