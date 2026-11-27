const form = document.querySelector('#message-form');
const status = document.querySelector('#form-status');
form.addEventListener('submit', async (e) => {
    e.preventDefault();
    status.textContent = '';
    try {
        const response = await fetch('/messages', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({message: form.elements.namedItem('message').value})
        });
        if (!response.ok) {
            status.textContent = (await response.text()).trim();
            return;
        }
        const data = await response.json();
        let ul = document.querySelector('ul');
        if (!ul) {
            ul = document.createElement('ul');
            status.after(ul);
        }
        const li = document.createElement('li');
        li.textContent = data.message;
        ul.prepend(li);
        form.reset();
    } catch (error) {
        status.textContent = 'Не удалось отправить сообщение. Попробуйте ещё раз.';
    }
});
