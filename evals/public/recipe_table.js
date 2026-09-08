function update_recipe_connections(connections) {
    const graphs = document.querySelectorAll('.recipe-table .graph');

    for (const graph of graphs) {
        const connections = graph.querySelectorAll('path');

        for (const connection of connections) {
            const from = connection.dataset.from;
            const to = connection.dataset.to;

            if (!from || !to) {
                continue;
            }

            const from_element = graph.querySelector(`[data-index="${from}"]`);
            const to_element = graph.querySelector(`[data-index="${to}"]`);

            if (!from_element || !to_element) {
                continue;
            }

            const x1 = from_element.offsetLeft + from_element.offsetWidth / 2;
            const y1 = from_element.offsetTop + from_element.offsetHeight / 2;
            const x2 = to_element.offsetLeft + to_element.offsetWidth / 2;
            const y2 = to_element.offsetTop + to_element.offsetHeight / 2;

            if (from == to) {
                connection.setAttribute('d', `M ${x1 - 5} ${y1 - 5} A 20 20 0 1 1 ${x1 + 5} ${y1 + 5}`);
            } else {
                connection.setAttribute('d', `M ${x1} ${y1} L ${x2} ${y2}`);
            }
        }
    }
}

window.addEventListener('load', () => {
    update_recipe_connections();
});

window.addEventListener('resize', () => {
    update_recipe_connections();
});
