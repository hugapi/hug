import 'package:material_ui/material_ui.dart';

class SignInFull implements Exception {
  const SignInFull();
}

class SignIn extends StatefulWidget {
  const SignIn({super.key, required this.route, required this.authenticate});
  final String route;
  final Future<void> Function(String) authenticate;

  @override
  State<SignIn> createState() => _SignInState();
}

class _SignInState extends State<SignIn> {
  final _value = TextEditingController();
  final _focus = FocusNode();
  bool _busy = false;
  String? _error;
  @override
  void dispose() {
    _value.dispose();
    _focus.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (_busy) return;
    final value = _value.text;
    if (value.trim().isEmpty ||
        value.length > 8192 ||
        value.contains(RegExp(r'[^ -~]'))) {
      setState(
        () => _error =
            'Enter a single line of printable ASCII, up to 8192 characters.',
      );
      _focus.requestFocus();
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    _value.clear();
    try {
      await widget.authenticate(value);
    } catch (error) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = error is SignInFull
              ? 'All sessions are in use. Sign out in another tab or wait for an idle session to expire.'
              : 'Sign-in failed. Check access and try again.';
        });
        _focus.requestFocus();
      }
    }
  }

  @override
  Widget build(BuildContext context) => Center(
    child: SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 480),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              'Sign in to ${widget.route}',
              style: Theme.of(context).textTheme.headlineMedium,
            ),
            const SizedBox(height: 12),
            const Text(
              'Continue only if you trust this local application. Its provider receives the full Authorization value for this session. Include the scheme if required.',
            ),
            const SizedBox(height: 20),
            // Flutter web can leave a focused password field read-only after
            // a denial. Remove the editing client while checking access.
            if (!_busy)
              TextField(
                // Flutter web can retain a hidden autofill field after disposal.
                autofillHints: null,
                controller: _value,
                focusNode: _focus,
                autofocus: true,
                obscureText: true,
                enableSuggestions: false,
                autocorrect: false,
                decoration: InputDecoration(
                  labelText: 'Authorization',
                  errorText: _error,
                  errorMaxLines: 5,
                ),
                onSubmitted: (_) => _submit(),
              ),
            const SizedBox(height: 16),
            FilledButton(
              onPressed: _busy ? null : _submit,
              child: Text(_busy ? 'Checking access…' : 'Sign in'),
            ),
          ],
        ),
      ),
    ),
  );
}
