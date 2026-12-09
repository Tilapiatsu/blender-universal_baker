# Todo

## Features

- [X] Baker based on custom Shader
- [ ] Bake from source ( selected to active )
  - [X] Cherry pick the list of sources for each target object
  - [ ] option to match source and target by name ?
  - [ ] option to load collection instead of objects -> updating objects in the collection change the setup ?
  - [ ] operator to match source and target by binding box
  - [X] Bake from source with Cage
  - [X] Cage Automatic Creation
  - [X] Allow user to choose the color of the cage in the UI
  - [ ] Export generated cage ?
  - [X] Cage Shader
  - [X] Cage distance painting
  - [X] Investigate live preview of bake with Ray Portal shader : It could help display the projection error or missed rays
  - [ ] add adaptive cage -> The cage vertex group is automatically generated to an optimal result ( maybe using
  occlusion ?)
- [ ] Add a percentage slider to increase or shrink the output resolution. It would help rendering preview easily by
inputing 10% of the resulution for exemple
- [ ] add ability to load a scene as background before baker ( usefull for AO )
- [ ] add feature to apply background color per baker
- [X] add bake from multires ? For Normal, displacement
- [X] Bake Skew Correction map
- [ ] Bake Decal ?
- [ ] Map Denoising ?
- [ ] Improve user control, feedback and reports
  - [ ] Add LOG in 3D viewport
  - [X] Add LOG into a panel
  - [ ] Add LOG into text datablock ?
  - [ ] Add Operator to open .log file in text editor
  - [/] Add Cancel, Pause, Resume Process -> does the executor need to be executed through a modal operators ?
  - [/] Add progress bar : In 3D Viewport ? In the UI ? Both ?
- [X] Every Adder ( Bake Group, Baker, Packer ) need to have a name collision prevention mechanism
- [X] add check for target objects without UV -> Skip the mesh and raise a warning or block the execution of the bake ?
- [X] add dynamic description to get and explain the registered tokens and transforms for filename
- [ ] add a debug option in the preference who allow to:
  - [ ] display uuid in the using
  - [ ] register the logger with debug severity
  - [ ] save UvOwnership mask to disk
- [X] Bake to Vertex Color
  - [X] Being able to bake to vertex color -> add a "bake target" enum [["Image", "Color Attribute"]]
  - [X] Adapt the planner to prevent creation of ownership task, accumulation map
  - [ ] may need specific accumulation or packer based on bmesh color manipulation
  - [X] Adapt the display visualization to work in both cases
  - [ ] investigate how colorspace can be applied
- [X] Preset System
- [ ] Bake external : Run another blender instance -> perform the bake -> import the result in current blender instance
- [ ] Bake network : Investigate the use of [Flamenco](https://flamenco.blender.org/) ?
- [ ] Create Feature to see normal map as normal in a shader

## Baker

- [X] Diffuse
- [X] Ambient Occlusion
- [X] Albedo
- [X] Curvature
  - [X] add option to have curvature using two Channel : [One for concave and one for convex](https://encrypted-tbn0.gstatic.com/images?q=tbn:ANd9GcSZwnsY3ePkCHIu-GvNyl-Kr7-27NMkMm-btlTj02CAiINIVGu0Ovo-lp5V&s=10)
- [X] Normal
  - [ ] add option to add a bevel shader in the normal map ?
- [X] Normal World Space
- [X] Position
- [X] Thickness
- [X] ID
- [ ] Mask
- [X] Displacement
- [ ] Opacity
- [X] Roughness
- [ ] Metalness
- [ ] Glossiness
- [X] Vector Displacement
- [X] Color Attribute
- [ ] Wireframe ?
- [X] UV
- [ ] Custom Shader ? -> Is it different than albedo
- [ ] AOV Baking ?

## QOL

- [X] force disable render visibility on all objects except the target objects before baking and recover after ?
- [X] Select the target/source object when selected from the UIList
- [ ] add an option to match render visibility to viewport visibility to prevent rendering hidden objects ?

## ISSUES

- [ ] Cage bake preview is broken -> The cage portal is not correct because the default value of an empty image in the shader editor is not 0 which result to a bad blending
