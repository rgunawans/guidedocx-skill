void main() => runApp(const ScannerApp());

class ScannerApp extends StatelessWidget {
  Widget build(BuildContext context) => MaterialApp(
        routes: {
          '/login': (context) => const LoginScreen(),
          '/scan': (_) => const ScanScreen(),
        },
      );
}
