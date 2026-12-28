class ScanScreen extends StatelessWidget {
  Widget build(BuildContext context) => Scaffold(
        drawer: Drawer(
          child: ListTile(title: const Text('Scan Ticket'), onTap: () => Navigator.pushNamed(context, '/scan')),
        ),
        body: Column(children: [
          if (user.role == 'supervisor')
            TextButton(onPressed: voidTicket, child: const Text('Void Ticket')),
        ]),
      );
}
