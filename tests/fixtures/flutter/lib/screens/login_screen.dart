class LoginScreen extends StatefulWidget {
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Sign In')),
        body: Form(
          key: formKey,
          child: Column(children: [
            TextFormField(
              decoration: const InputDecoration(labelText: 'Badge Number'),
              validator: (v) => v!.isEmpty ? 'Badge number is required' : null,
            ),
            ElevatedButton(onPressed: submit, child: const Text('Sign In')),
          ]),
        ),
      );
}
