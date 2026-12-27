import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/tool_browser.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('filters lazily, retains drafts and selection through reflow', (
    tester,
  ) async {
    final tools = List.generate(
      1000,
      (i) => <String, dynamic>{
        'id': 'tool_$i',
        'title': 'Task $i',
        'description': 'operation $i',
        'group': i == 999 ? 'Shipping' : 'Workshop',
        'fields': [
          {'label': 'Field $i'},
        ],
      },
    );
    final built = <String>{};
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ToolBrowser(
            tools: tools,
            render: (tool, width) {
              built.add(tool['id']);
              return TextField(key: ValueKey<String>(tool['id']));
            },
          ),
        ),
      ),
    );
    expect(built, {'tool_0'});
    await tester.enterText(find.byKey(const ValueKey('tool_0')), '007');
    await tester.enterText(find.byType(TextField).first, 'shipping');
    await tester.pumpAndSettle();
    await tester.tap(find.text('Task 999'));
    await tester.pumpAndSettle();
    expect(built, {'tool_0', 'tool_999'});
    await tester.enterText(find.byKey(const ValueKey('tool_999')), 'draft');
    await tester.binding.setSurfaceSize(const Size(375, 740));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpAndSettle();
    expect(find.text('draft'), findsOneWidget);
    await tester.enterText(find.byType(TextField).first, 'Field 0');
    await tester.pumpAndSettle();
    await tester.tap(find.text('Task 0'));
    await tester.pumpAndSettle();
    expect(find.text('007'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
