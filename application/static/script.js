


async function test() {
    const counties = await fetch("/static/fylker.json").then(r => r.json());
    const municipalities = await fetch("/static/kommuner.json").then(r => r.json());

    const map_container = document.querySelector("#map-container");


    counties.counties.forEach(county => {
        const newElement = document.createElementNS(
            "http://www.w3.org/2000/svg",
            "path"
        );

        newElement.setAttribute("d", county.path);
        newElement.setAttribute("id", county.id);
        newElement.classList.add("county");

        map_container.appendChild(newElement);

        newElement.addEventListener("click", ()=> countiesOnClick(newElement, county))
        newElement.addEventListener("mouseenter", () => { newElement.classList.add("county-hover"); });
        newElement.addEventListener("mouseleave", () => { newElement.classList.remove("county-hover") });
    });    
}


function countiesOnClick(element, county) {
    console.log(`Clicked ${county.name}!`)
}




test();
