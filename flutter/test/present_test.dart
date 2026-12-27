import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/visual_block.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets(
    'inert inspection keeps authored two-column rows and heading semantics',
    (tester) async {
      Future<List<Rect>> render(bool inspect) async {
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: HugVisualBlock(
                node: const {
                  'kind': 'row',
                  'children': [
                    {'kind': 'heading', 'text': 'First'},
                    {'kind': 'text', 'text': 'Second'},
                    {'kind': 'text', 'text': 'Third'},
                  ],
                },
                render: (_) => throw StateError('Unexpected control'),
                present: inspect
                    ? (node, body) => KeyedSubtree(
                        key: ValueKey<String>(node['text'] ?? 'row'),
                        child: body,
                      )
                    : null,
              ),
            ),
          ),
        );
        expect(find.bySemanticsLabel('First'), findsOneWidget);
        return [
          for (final label in ['First', 'Second', 'Third'])
            tester.getRect(find.text(label)),
        ];
      }

      final baseline = await render(false);
      expect(baseline.last.top, greaterThan(baseline.first.top));
      expect(await render(true), baseline);
      for (final key in ['row', 'First', 'Second', 'Third']) {
        expect(find.byKey(ValueKey(key)), findsOneWidget);
      }
    },
  );
}
