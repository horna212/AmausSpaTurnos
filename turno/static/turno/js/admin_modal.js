document.addEventListener('DOMContentLoaded', () => {
    const modal = document.getElementById('modalNuevoEmpleado');
    const btnAbrir = document.getElementById('btnAbrirModal');
    const btnCerrar = document.getElementById('btnCerrarModal');
    const btnCancelar = document.getElementById('btnCancelarModal');

    function toggleModal() {
        if (modal) {
            modal.classList.toggle('hidden');
        }
    }

    if (btnAbrir) btnAbrir.addEventListener('click', toggleModal);
    if (btnCerrar) btnCerrar.addEventListener('click', toggleModal);
    if (btnCancelar) btnCancelar.addEventListener('click', toggleModal);
    
    // Cerrar al hacer clic fuera de la ventana blanca
    if (modal) {
        modal.addEventListener('click', (e) => {
            if (e.target === modal) toggleModal();
        });
    }
});